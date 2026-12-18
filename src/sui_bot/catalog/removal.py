"""Delete unused bot catalog records after local and native usage checks."""

from dataclasses import dataclass
from datetime import datetime

import aiosqlite

from sui_bot.catalog import draft_store
from sui_bot.catalog.binding.store import binding
from sui_bot.catalog.models import (
    CatalogConflict,
    CatalogKey,
    CatalogUnavailable,
    Positive,
    SaleState,
    Value,
)
from sui_bot.identifiers import SQLITE_INTEGER_MAX
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.subscriptions.reading import NativeSubscriptions, observe_clients, recognize_paid


class RemovalTarget(Value):
    offer_key: CatalogKey
    revision: Positive
    period_key: CatalogKey | None = None


class CatalogRecordInUse(RuntimeError):
    """A retained record or the observed panel access needs this identity."""


class CatalogUsageUnavailable(RuntimeError):
    """The available facts do not justify physical removal."""


@dataclass(frozen=True)
class UsageScope:
    aliases: tuple[str, ...]
    period_keys: frozenset[str]


async def local_scope(
    connection: aiosqlite.Connection,
    origin: View,
    target: RemovalTarget,
    panel_key: str | None,
    now: datetime,
) -> UsageScope:
    if not origin.requires_admin:
        raise NavigationUnavailable()
    await require_current(connection, origin, now=now)
    offer = await draft_store.require_offer(connection, target.offer_key)
    if offer["revision"] != target.revision or target.revision == SQLITE_INTEGER_MAX:
        raise CatalogConflict()
    selected = await binding(connection, target.offer_key)
    if selected is not None and selected.panel_key != panel_key:
        raise CatalogUsageUnavailable()
    async with connection.execute(
        "SELECT EXISTS(SELECT 1 FROM commercial_orders WHERE offer_key=? "
        "AND (? IS NULL OR period_key=?)),"
        "EXISTS(SELECT 1 FROM trial_grants WHERE json_extract(source_json,'$.offer')=? "
        "AND (? IS NULL OR json_extract(source_json,'$.period')=?)),"
        "EXISTS(SELECT 1 FROM catalog_group_bindings WHERE offer_key=?)",
        (
            target.offer_key,
            target.period_key,
            target.period_key,
            target.offer_key,
            target.period_key,
            target.period_key,
            target.offer_key,
        ),
    ) as cursor:
        references = await cursor.fetchone()
    if references is None:
        raise CatalogUsageUnavailable()
    if any(references):
        raise CatalogRecordInUse()
    async with connection.execute(
        "SELECT marker FROM catalog_plan_markers WHERE offer_key=? ORDER BY marker",
        (target.offer_key,),
    ) as cursor:
        aliases = tuple(row["marker"] for row in await cursor.fetchall())
    if target.offer_key not in aliases:
        raise CatalogUsageUnavailable()
    if target.period_key is None:
        # Imported aliases can carry legacy paid history outside the current bot DB.
        if len(aliases) > 1:
            raise CatalogRecordInUse()
        return UsageScope(aliases, frozenset())
    return await period_scope(connection, target, SaleState(offer["state"]), aliases)


async def period_scope(
    connection: aiosqlite.Connection,
    target: RemovalTarget,
    state: SaleState,
    aliases: tuple[str, ...],
) -> UsageScope:
    async with connection.execute(
        "SELECT key FROM catalog_periods WHERE offer_key=?", (target.offer_key,)
    ) as cursor:
        keys = frozenset(row["key"] for row in await cursor.fetchall())
    if target.period_key is None or target.period_key not in keys:
        raise CatalogUnavailable()
    if state is not SaleState.DRAFT:
        await draft_store.require_renewable_period(connection, target.offer_key, target.period_key)
    return UsageScope(aliases, keys)


class CatalogRemoval:
    def __init__(
        self,
        database: Database,
        panel: NativeSubscriptions | None,
        panel_key: str | None,
    ) -> None:
        self.database, self.panel, self.panel_key = database, panel, panel_key

    async def review(self, origin: View, target: RemovalTarget, *, now: datetime) -> UsageScope:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            scope = await local_scope(connection, origin, target, self.panel_key, now)
        if self.panel is None:
            raise CatalogUsageUnavailable()
        current = await observe_clients(self.panel)
        plans = dict.fromkeys(scope.aliases, target.offer_key)
        for access in recognize_paid(current, plans):
            period = access.markers.period_key
            if target.period_key is None or period == target.period_key:
                raise CatalogRecordInUse()
            if period is None or period not in scope.period_keys:
                raise CatalogUsageUnavailable()
        return scope

    async def confirm(self, origin: View, target: RemovalTarget, *, now: datetime) -> None:
        evidence = await self.review(origin, target, now=now)
        async with self.database.transaction() as connection:
            if await local_scope(connection, origin, target, self.panel_key, now) != evidence:
                raise CatalogConflict()
            if target.period_key is None:
                await connection.execute(
                    "DELETE FROM catalog_native_group_bindings WHERE offer_key=?",
                    (target.offer_key,),
                )
                await connection.execute(
                    "DELETE FROM catalog_plan_markers WHERE offer_key=?", (target.offer_key,)
                )
                await connection.execute(
                    "DELETE FROM catalog_periods WHERE offer_key=?", (target.offer_key,)
                )
                await connection.execute(
                    "DELETE FROM catalog_offers WHERE key=?", (target.offer_key,)
                )
            else:
                await draft_store.touch(
                    connection, target.offer_key, target.revision, to_timestamp(now)
                )
                await connection.execute(
                    "DELETE FROM catalog_periods WHERE offer_key=? AND key=?",
                    (target.offer_key, target.period_key),
                )
