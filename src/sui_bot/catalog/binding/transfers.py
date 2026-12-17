"""A reviewed complete marker inventory, never guessed from group membership."""

import hashlib
import json
from datetime import datetime
from typing import Protocol

import aiosqlite

from sui_bot.catalog import draft_store
from sui_bot.catalog.binding import store
from sui_bot.catalog.binding.models import GroupChanged, GroupUnavailable
from sui_bot.catalog.group_facts import verified_group
from sui_bot.catalog.models import CatalogKey, Positive, SaleState, Value
from sui_bot.integrations.panel.native.changes import fingerprint
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from sui_bot.navigation.models import View
from sui_bot.navigation.sources import require_current
from sui_bot.orders.access.review import Panel
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.subscriptions.reading import NativeSubscriptions, observe_clients, recognize_paid


class Inventory(Panel, NativeSubscriptions, Protocol):
    pass


class Plan(Value):
    offer: CatalogKey
    revision: Positive
    previous: str
    destination: str
    digest: str
    affected: int
    unsafe: int


async def aliases(conn: aiosqlite.Connection, key: str) -> dict[str, str]:
    async with conn.execute(
        "SELECT marker FROM catalog_plan_markers WHERE offer_key=? ORDER BY marker", (key,)
    ) as cur:
        result = {row[0]: key for row in await cur.fetchall()}
    if not result:
        raise GroupUnavailable()
    return result


async def protected(conn: aiosqlite.Connection, client: int) -> bool:
    async with conn.execute(
        "SELECT 1 FROM commercial_orders o "
        "LEFT JOIN commercial_order_closures x ON x.order_id=o.id "
        "LEFT JOIN service_fences s ON s.order_id=o.id "
        "LEFT JOIN commercial_access_applications a ON a.order_id=o.id "
        "WHERE json_extract(o.snapshot_json,'$.target.client_id')=? "
        "AND coalesce(a.phase,'')!='applied' "
        "AND (s.order_id IS NOT NULL OR x.order_id IS NULL) "
        "UNION ALL SELECT 1 FROM service_corrections r JOIN commercial_access_applications a "
        "ON a.order_id=r.order_id WHERE r.phase='claimed' AND a.native_client_id=? LIMIT 1",
        (client, client),
    ) as cur:
        return await cur.fetchone() is not None


async def clear(conn: aiosqlite.Connection, key: str) -> None:
    async with conn.execute(
        "SELECT 1 FROM access_maintenance m JOIN binding_transfers b ON m.transfer_id=b.id "
        "WHERE b.offer_key=? AND m.phase NOT IN ('done','superseded') "
        "UNION ALL SELECT 1 FROM commercial_access_applications a "
        "JOIN commercial_orders o ON o.id=a.order_id WHERE o.offer_key=? AND a.phase!='applied'",
        (key, key),
    ) as cur:
        if await cur.fetchone():
            raise GroupUnavailable()


class Transfers:
    def __init__(self, db: Database, panel: Inventory, panel_key: str) -> None:
        self.db, self.panel, self.key = db, panel, panel_key

    async def inventory(
        self, key: str, revision: int, name: str
    ) -> tuple[Plan, NativeGroupFacts, dict[int, str], dict[str, str]]:
        group = await verified_group(self.panel, self.key, name)
        if not group.ready:
            raise GroupUnavailable()
        async with self.db.connect() as conn:
            await conn.execute("BEGIN")
            row = await draft_store.require_offer(conn, key)
            binding = await store.binding(conn, key)
            plans = await aliases(conn, key)
            await clear(conn, key)
        if (
            row["state"] == SaleState.DRAFT
            or row["revision"] != revision
            or not binding
            or binding.panel_key != self.key
            or binding.group_name == name
        ):
            raise GroupChanged()
        people = recognize_paid(await observe_clients(self.panel), plans)
        changes = {}
        unsafe = 0
        for person in people:
            listed = person.client
            if listed.group == name:
                continue
            card = await self.panel.client(listed.id)
            if (listed.id, listed.created_at, listed.name, listed.desc, listed.group) != (
                card.id,
                card.created_at,
                card.name,
                card.desc,
                card.group,
            ):
                raise GroupChanged()
            changes[card.id] = fingerprint(card)
            if not (card.up or card.down):
                unsafe += 1
        data = json.dumps(
            [self.key, group.fingerprint(), sorted(changes.items()), plans], sort_keys=True
        )
        return (
            Plan(
                offer=key,
                revision=revision,
                previous=binding.group_name,
                destination=name,
                digest=hashlib.sha256(data.encode()).hexdigest(),
                affected=len(changes),
                unsafe=unsafe,
            ),
            group,
            changes,
            plans,
        )

    async def approve(self, view: View, plan: Plan, now: datetime) -> None:
        if (
            not view.requires_admin
            or plan.unsafe
            or view.state.route != "admin.catalog.transfer"
            or view.state.params != plan.model_dump()
            or "save" not in view.state.actions
        ):
            raise GroupUnavailable()
        current, group, changes, plans = await self.inventory(
            plan.offer, plan.revision, plan.destination
        )
        if current != plan:
            raise GroupChanged()
        stamp = to_timestamp(now)
        async with self.db.transaction() as conn:
            await require_current(conn, view, now=now)
            await clear(conn, plan.offer)
            binding = await store.binding(conn, plan.offer)
            if (
                not binding
                or binding.panel_key != self.key
                or binding.group_name != plan.previous
                or await aliases(conn, plan.offer) != plans
            ):
                raise GroupChanged()
            for client in changes:
                if await protected(conn, client):
                    raise GroupUnavailable()
            await draft_store.touch(conn, plan.offer, plan.revision, stamp)
            await conn.execute(
                "UPDATE catalog_native_group_bindings SET group_name=?,group_fingerprint=?,"
                "verified_at=? WHERE offer_key=?",
                (group.name, group.fingerprint(), stamp, plan.offer),
            )
            await conn.execute(
                "INSERT INTO binding_transfers VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    view.token,
                    view.actor_id,
                    stamp,
                    self.key,
                    plan.offer,
                    plan.revision,
                    plan.previous,
                    group.name,
                    group.fingerprint(),
                ),
            )
            await conn.executemany(
                "INSERT INTO access_maintenance(panel_key,client_id,source_hash,transfer_id,phase) "
                "VALUES(?,?,?,?,'pending')",
                [(self.key, k, v, view.token) for k, v in changes.items()],
            )
