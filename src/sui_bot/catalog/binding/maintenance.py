"""One claimed native edit per approved client or new inherited technical basis."""

import hashlib
import json
import logging
from contextlib import suppress
from datetime import UTC, datetime

import aiosqlite

from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.binding.transfers import Inventory, aliases, protected
from sui_bot.catalog.group_facts import verified_group
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.changes import ExistingEdit, can_preserve, fingerprint
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.orders.application import edits
from sui_bot.storage.database import Database
from sui_bot.subscriptions.markers import paid_markers
from sui_bot.subscriptions.reading import observe_clients
from sui_bot.trials import basis, store
from sui_bot.trials.models import Grant, TrialUnavailable
from sui_bot.trials.reading import TrialReads, owned

LOGGER = logging.getLogger(__name__)


def technical(source: basis.Basis) -> tuple[str, int, bool, int]:
    terms = source.period.terms
    return (
        source.binding.group_name,
        terms.quota_bytes or 0,
        terms.auto_reset,
        terms.reset_days or 0,
    )


def basis_hash(source: basis.Basis) -> str:
    return hashlib.sha256(json.dumps(technical(source)).encode()).hexdigest()


def preserve(card: NativeClient, group: str, source: basis.Basis | None = None) -> ExistingEdit:
    volume, auto, days, date = card.volume, card.auto_reset, card.reset_days, card.next_reset
    if source is not None:
        group, volume, auto, days = technical(source)
        if not auto:
            date = 0
        elif not card.auto_reset:
            date = int(datetime.now(UTC).timestamp()) + days * 86400
        elif date <= int(datetime.now(UTC).timestamp()):
            raise GroupUnavailable()
    return ExistingEdit(
        client_id=card.id,
        name=card.name,
        created_at=card.created_at,
        before=fingerprint(card),
        desc=card.desc,
        group=group,
        enable=card.enable,
        delay_start=card.delay_start,
        expiry=card.expiry,
        volume=volume,
        auto_reset=auto,
        reset_days=days,
        next_reset=date,
        reset=False,
        up=card.up,
        down=card.down,
        total_up=card.total_up,
        total_down=card.total_down,
    )


class Maintenance(PeriodicWorker):
    def __init__(self, db: Database, panel: Inventory, panel_key: str) -> None:
        self.db, self.panel, self.key = db, panel, panel_key
        self.after = 0
        self.grant_offset = 0
        super().__init__(self.scan, name="group-assignments", interval=30, logger=LOGGER)

    @staticmethod
    def changed(grant: Grant, previous: dict[str, str], selected: basis.Basis) -> bool:
        original = grant.target
        initial = (original.group, original.volume, original.auto_reset, original.reset_days)
        if grant.id in previous:
            return previous[grant.id] != basis_hash(selected)
        return initial != technical(selected)

    async def inherit(self) -> None:
        grants = await TrialReads(self.db, self.panel, self.key).current_grants()
        if not grants:
            return
        async with self.db.connect() as conn:
            await conn.execute("BEGIN")
            selected = await basis.select(conn, self.key, inherited=True)
            async with conn.execute(
                "SELECT grant_id,basis_hash FROM access_maintenance WHERE panel_key=? "
                "AND grant_id IS NOT NULL AND phase='done' ORDER BY id",
                (self.key,),
            ) as cur:
                previous = {row[0]: row[1] for row in await cur.fetchall()}
        group = await verified_group(
            self.panel, self.key, selected.binding.group_name, self.db, "trial"
        )
        if not group.ready:
            raise TrialUnavailable()
        clients = {card.id: card for card in await observe_clients(self.panel)}
        observed = []
        batch = grants[self.grant_offset : self.grant_offset + 8]
        self.grant_offset = (self.grant_offset + len(batch)) % len(grants) if batch else 0
        for grant in batch:
            client = clients.get(grant.client_id or 0)
            if client is None or not owned(client, grant):
                continue
            if not self.changed(grant, previous, selected):
                continue
            card = await self.panel.client(client.id)
            if (
                not owned(card, grant)
                or card.created_at != client.created_at
                or (card.group, card.volume, card.auto_reset, card.reset_days)
                == technical(selected)
            ):
                continue
            observed.append((grant.id, card.id, fingerprint(card)))
        if observed:
            await self.enqueue_inherited(selected, observed)

    async def enqueue_inherited(
        self, selected: basis.Basis, observed: list[tuple[str, int, str]]
    ) -> None:
        async with self.db.transaction() as conn:
            if await basis.select(conn, self.key, inherited=True) != selected:
                return
            for grant_id, client_id, digest in observed:
                if not await protected(conn, client_id):
                    await conn.execute(
                        "INSERT INTO access_maintenance(panel_key,client_id,source_hash,grant_id,"
                        "basis_hash,phase) VALUES(?,?,?,?,?,'pending') ON CONFLICT DO NOTHING",
                        (self.key, client_id, digest, grant_id, basis_hash(selected)),
                    )

    async def scan(self) -> None:
        with suppress(TrialUnavailable, GroupUnavailable, PanelError):
            await self.inherit()
        async with (
            self.db.connect() as conn,
            conn.execute(
                "SELECT id FROM access_maintenance WHERE panel_key=? AND id>? "
                "AND phase IN ('pending','claimed') ORDER BY id LIMIT 8",
                (self.key, self.after),
            ) as cur,
        ):
            rows = tuple(await cur.fetchall())
        for row in rows:
            self.after = row[0]
            try:
                await self.apply(row[0])
            except PanelError, GroupUnavailable, TrialUnavailable:
                LOGGER.warning("Native maintenance is awaiting a verified target")
        if len(rows) < 8:
            self.after = 0

    async def apply(self, index: int) -> None:
        async with (
            self.db.connect() as conn,
            conn.execute(
                "SELECT m.*,b.offer_key,b.new_group,b.group_hash FROM access_maintenance m "
                "LEFT JOIN binding_transfers b ON m.transfer_id=b.id "
                "WHERE m.id=? AND m.panel_key=?",
                (index, self.key),
            ) as cur,
        ):
            row = await cur.fetchone()
        if not row or row["phase"] not in ("pending", "claimed"):
            return
        card = await self.panel.client(row["client_id"])
        edit: ExistingEdit | None
        if row["phase"] == "claimed":
            if not await edits.issued(self.db, edits.Operation.MAINTENANCE, index):
                return
            edit = ExistingEdit.model_validate_json(row["target"])
        else:
            edit = await self.claim(row, card)
            if edit is None:
                return
            outcome = await edits.send(
                self.db, edits.Operation.MAINTENANCE, index, self.panel.edit_access(edit)
            )
            if outcome == edits.Outcome.REJECTED:
                return
            card = await self.panel.client(row["client_id"])
        if edit.applied(card):
            await self.finish(index, "done")
        elif fingerprint(card) != edit.before:
            await self.finish(index, "review")

    async def finish(self, index: int, state: str) -> None:
        async with self.db.transaction() as conn:
            await conn.execute(
                "UPDATE access_maintenance SET phase=? WHERE id=? AND phase='claimed'",
                (state, index),
            )

    async def current_grant(
        self,
        conn: aiosqlite.Connection,
        row: aiosqlite.Row,
        card: NativeClient,
        selected: basis.Basis,
    ) -> bool:
        current = await basis.select(conn, self.key, inherited=True)
        async with conn.execute(
            "SELECT telegram_id FROM trial_grants WHERE id=?", (row["grant_id"],)
        ) as cur:
            owner = await cur.fetchone()
        if owner is None:
            return False
        grant = await store.latest(conn, owner[0], self.key)
        return (
            current == selected
            and basis_hash(current) == row["basis_hash"]
            and grant is not None
            and grant.id == row["grant_id"]
            and owned(card, grant)
        )

    async def destination(self, row: aiosqlite.Row) -> tuple[str, basis.Basis | None]:
        name = row["new_group"]
        selected = None
        if row["grant_id"]:
            async with self.db.connect() as conn:
                selected = await basis.select(conn, self.key, inherited=True)
                name = selected.binding.group_name
        group = await verified_group(
            self.panel, self.key, name, self.db, "trial" if selected else "plan:" + row["offer_key"]
        )
        if not group.ready or (row["group_hash"] and group.fingerprint() != row["group_hash"]):
            raise GroupUnavailable()
        return name, selected

    async def claim(self, row: aiosqlite.Row, card: NativeClient) -> ExistingEdit | None:
        name, selected = await self.destination(row)
        async with self.db.transaction() as conn:
            if await protected(conn, card.id):
                return None
            valid = card.id == row["client_id"] and fingerprint(card) == row["source_hash"]
            if selected:
                valid = valid and await self.current_grant(conn, row, card, selected)
            else:
                plans = await aliases(conn, row["offer_key"])
                valid = valid and paid_markers(card.desc, plans) is not None
            if not valid:
                await conn.execute(
                    "UPDATE access_maintenance SET phase=? WHERE id=? AND phase='pending'",
                    ("superseded" if selected else "review", row["id"]),
                )
                return None
            if not can_preserve(card):
                return None
            edit = preserve(card, name, selected)
            async with conn.execute(
                "UPDATE access_maintenance SET phase='claimed',target=? "
                "WHERE id=? AND phase='pending'",
                (edit.model_dump_json(), row["id"]),
            ) as cur:
                return edit if cur.rowcount == 1 else None
