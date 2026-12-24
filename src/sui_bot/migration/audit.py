"""Only the existing read API is used to reconcile the isolated panel inventory."""

from dataclasses import dataclass
from typing import Protocol

from sui_bot import local_access
from sui_bot.catalog.binding.models import GroupReader, GroupUnavailable
from sui_bot.catalog.group_facts import verified_group
from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.external_sources.impact import InspectionInventory
from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.storage.database import Database
from sui_bot.subscriptions.reading import NativeSubscriptions, observe_clients, recognize_paid
from sui_bot.trials import basis
from sui_bot.trials.models import TrialUnavailable


class Reader(GroupReader, NativeSubscriptions, Protocol):
    pass


@dataclass(frozen=True)
class Result:
    clients: int
    managed: int
    unmatched: int
    unknown_owners: int
    wrong_group: int
    changed_groups: int
    unready: int


async def trial_unready(db: Database, panel: Reader, panel_key: str) -> bool:
    async with db.connect() as conn:
        policy = await local_access.read(conn, panel_key, "trial")
    try:
        if not (await FeatureRepository(db).get()).enabled(Feature.TRIAL):
            if policy.revision:
                await local_access.resolve(db, panel, panel_key, "trial")
            return False
        async with db.connect() as conn:
            selected = await basis.select(conn, panel_key)
        group = await verified_group(panel, panel_key, selected.binding.group_name, db, "trial")
        return not group.ready
    except GroupUnavailable, TrialUnavailable:
        return True


async def audit(
    db: Database, panel: Reader, panel_key: str, *, inventory: InspectionInventory | None = None
) -> Result:
    entries = await CatalogMarkers(db).read()
    aliases = {key.marker: key.offer_key for key in entries}
    async with db.connect() as conn:
        await conn.execute("BEGIN")
        async with conn.execute("SELECT telegram_id FROM customers") as cur:
            people = {r[0] for r in await cur.fetchall()}
        async with conn.execute(
            "SELECT offer_key,panel_key,group_name,group_fingerprint "
            "FROM catalog_native_group_bindings"
        ) as cur:
            rows = await cur.fetchall()
    if any(row[1] != panel_key for row in rows):
        raise ValueError("Panel context mismatch")
    groups = {row[0]: row[2] for row in rows}
    changed = 0
    unready = int(await trial_unready(db, panel, panel_key))
    for offer, _, name, before in rows:
        try:
            group = await verified_group(panel, panel_key, name, db, "plan:" + offer)
        except GroupUnavailable:
            unready += 1
            continue
        changed += int(before != group.fingerprint())
        unready += int(not group.ready)
    clients = await observe_clients(panel)
    if inventory is not None:
        inventory.check_list(clients)
    matches = recognize_paid(clients, aliases)
    return Result(
        len(clients),
        len(matches),
        len(clients) - len(matches),
        sum(p.markers.telegram_id not in people for p in matches),
        sum(p.client.group != groups.get(p.markers.offer_key) for p in matches),
        changed,
        unready,
    )
