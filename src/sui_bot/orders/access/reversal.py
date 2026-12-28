"""One exact inverse for a proven final contribution, never a reconstruction of usage."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import aiosqlite

from sui_bot import warp_access
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.group_facts import verified_group
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.changes import ExistingEdit, can_preserve, fingerprint
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.integrations.panel.native.warp import Assignment
from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.orders import admission
from sui_bot.orders.access.review import Panel, bound, owner, require_idle
from sui_bot.orders.application import edits
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.models import ActiveOrderConflict
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp


@dataclass(frozen=True)
class Proof:
    order: str
    kind: str
    ref: str
    actor: int
    prior: NativeClient | None
    applied: NativeClient
    reset: bool
    sequence: int
    warp: Assignment | None = None


def inverse_profiles(proof: Proof, current: NativeClient) -> Assignment | None:
    if proof.kind != "change" or proof.warp is None:
        return None
    if not current.guarded_write or not proof.warp.matches(current.warp_profiles):
        raise ApplicationUnavailable()
    return proof.warp.inverse()


def inverse(proof: Proof, current: NativeClient) -> ExistingEdit:
    applied, prior = proof.applied, proof.prior
    if (
        current.inbounds != applied.inbounds
        or fingerprint(current) != fingerprint(applied)
        or not can_preserve(current)
    ):
        raise ApplicationUnavailable()
    if (
        current.up < applied.up
        or current.down < applied.down
        or current.total_up != applied.total_up
        or current.total_down != applied.total_down
    ):
        raise ApplicationUnavailable()
    if proof.kind == "purchase" and prior is None:
        desired = current.model_copy(update={"enable": False})
    elif prior and proof.kind in {"renew", "change"} and not proof.reset:
        if (
            prior.id != current.id
            or prior.created_at != current.created_at
            or prior.name != current.name
        ):
            raise ApplicationUnavailable()
        desired = prior
    else:
        raise ApplicationUnavailable()
    return ExistingEdit(
        warp=inverse_profiles(proof, current),
        local_ids=sorted(desired.inbounds) if desired.inbounds != current.inbounds else None,
        previous_ids=current.inbounds,
        client_id=current.id,
        created_at=current.created_at,
        before=fingerprint(current),
        name=current.name,
        group=desired.group,
        desc=desired.desc,
        enable=desired.enable,
        delay_start=desired.delay_start,
        expiry=desired.expiry,
        volume=desired.volume,
        auto_reset=desired.auto_reset,
        reset_days=desired.reset_days,
        next_reset=desired.next_reset,
        reset=False,
        up=current.up,
        down=current.down,
        total_up=current.total_up,
        total_down=current.total_down,
    )


async def proof_for(conn: aiosqlite.Connection, order: str) -> Proof | None:
    async with conn.execute(
        "SELECT o.kind,o.customer_ref,c.telegram_id,b.card,s.card,"
        "json_extract(a.target_json,'$.reset'),s.sequence,json_extract(a.target_json,'$.warp') "
        "FROM commercial_orders o JOIN commercial_access_applications a ON o.id=a.order_id "
        "JOIN customers c ON o.customer_ref=c.customer_ref JOIN service_after s ON s.order_id=o.id "
        "LEFT JOIN service_before b ON b.order_id=o.id WHERE o.id=? AND a.phase='applied'",
        (order,),
    ) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    # Matching fields after a lost response establish current service only.
    # An automatic inverse also needs evidence that this command was accepted.
    if await edits.recorded(conn, edits.Operation.APPLICATION, order) != edits.Outcome.ACKNOWLEDGED:
        return None
    return Proof(
        order,
        row[0],
        row[1],
        row[2],
        NativeClient.model_validate_json(row[3]) if row[3] else None,
        NativeClient.model_validate_json(row[4]),
        bool(row[5]),
        row[6],
        Assignment.model_validate_json(row[7]) if row[7] else None,
    )


async def permitted(conn: aiosqlite.Connection, proof: Proof, panel_key: str) -> str:
    identifier = proof.applied.id
    await admission.require_clear(conn, proof.ref, excluding=proof.order)
    await require_idle(conn, panel_key, identifier)
    async with conn.execute(
        "SELECT 1 FROM commercial_access_applications a "
        "LEFT JOIN service_after s ON s.order_id=a.order_id "
        "LEFT JOIN service_corrections r ON r.order_id=a.order_id "
        "WHERE a.panel_key=? AND a.native_client_id=? AND a.order_id!=? "
        "AND (s.sequence IS NULL OR s.sequence>? OR ?='purchase') "
        "AND COALESCE(r.phase,'')!='corrected' LIMIT 1",
        (panel_key, identifier, proof.order, proof.sequence, proof.kind),
    ) as cur:
        if await cur.fetchone():
            raise ApplicationUnavailable()
    await owner(conn, proof.actor, proof.applied)
    source = proof.prior or proof.applied
    plan = await owner(conn, proof.actor, source)
    if await bound(conn, plan, panel_key) != source.group:
        raise ApplicationUnavailable()
    return source.group


async def register(conn: aiosqlite.Connection, key: str, target: ExistingEdit | None) -> bool:
    stamp = to_timestamp(datetime.now(UTC))
    result = await conn.execute(
        "INSERT INTO service_corrections VALUES(?,?,?,?) ON CONFLICT(order_id) DO NOTHING",
        (
            key,
            "claimed" if target else "review",
            target.model_dump_json() if target else None,
            stamp,
        ),
    )
    return result.rowcount == 1


class Corrections(PeriodicWorker):
    def __init__(self, db: Database, panel: Panel, panel_key: str) -> None:
        self.db, self.panel, self.key = db, panel, panel_key
        super().__init__(
            self.scan, name="full-refunds", interval=60, logger=logging.getLogger(__name__)
        )

    async def scan(self) -> None:
        async with (
            self.db.connect() as conn,
            conn.execute(
                "SELECT p.order_id,r.proposal FROM payment_adjustments p "
                "JOIN commercial_access_applications a ON a.order_id=p.order_id "
                "LEFT JOIN service_after s ON s.order_id=p.order_id "
                "LEFT JOIN service_corrections r ON r.order_id=p.order_id "
                "WHERE p.state='full' AND a.phase='applied' AND a.panel_key=? "
                "AND (r.phase='claimed' OR r.phase IS NULL) "
                "ORDER BY s.sequence DESC,p.id DESC LIMIT 8",
                (self.key,),
            ) as cur,
        ):
            work = await cur.fetchall()
        for order, proposal in work:
            try:
                if proposal:
                    await self.readback(order, ExistingEdit.model_validate_json(proposal))
                else:
                    await self.attempt(order)
            except (
                ApplicationUnavailable,
                ActiveOrderConflict,
                GroupUnavailable,
                PanelError,
                ValueError,
            ):
                async with self.db.transaction() as conn:
                    await register(conn, order, None)
                    await conn.execute(
                        "UPDATE service_corrections SET phase='review' "
                        "WHERE order_id=? AND phase='claimed'",
                        (order,),
                    )

    async def attempt(self, order: str) -> None:
        async with self.db.connect() as conn:
            proof = await proof_for(conn, order)
            if not proof:
                raise ApplicationUnavailable()
            group = await permitted(conn, proof, self.key)
            plan = await owner(conn, proof.actor, proof.prior or proof.applied)
        if not (await verified_group(self.panel, self.key, group, self.db, "plan:" + plan)).ready:
            raise ApplicationUnavailable()
        target = inverse(proof, await self.panel.client(proof.applied.id))
        async with self.db.transaction() as conn:
            await permitted(conn, proof, self.key)
            if not await register(conn, order, target):
                return
        await edits.send(self.db, edits.Operation.CORRECTION, order, self.panel.edit_access(target))
        await self.readback(order, target)

    async def readback(self, order: str, target: ExistingEdit) -> None:
        if not await edits.issued(self.db, edits.Operation.CORRECTION, order):
            return
        card = await self.panel.client(target.client_id)
        async with self.db.transaction() as conn:
            result = await edits.recorded(conn, edits.Operation.CORRECTION, order)
            confirmed = result == edits.Outcome.ACKNOWLEDGED and target.applied(card)
            state = "corrected" if confirmed else "review"
            changed = await conn.execute(
                "UPDATE service_corrections SET phase=?,observed_at=max(observed_at,?) "
                "WHERE order_id=? AND phase='claimed' AND proposal=?",
                (state, to_timestamp(datetime.now(UTC)), order, target.model_dump_json()),
            )
            if confirmed and changed.rowcount:
                await warp_access.remember(conn, self.key, card, target.warp)
