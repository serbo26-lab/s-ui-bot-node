"""Bounded period lists and exact cards share a consistent draft-label snapshot."""

from dataclasses import dataclass

import aiosqlite

from sui_bot.catalog import draft_store
from sui_bot.catalog import rows as catalog_rows
from sui_bot.catalog.models import CatalogUnavailable, Period, SaleState
from sui_bot.catalog.ordering import Neighbors, neighbors
from sui_bot.catalog.queries import CatalogPosition, page_limit
from sui_bot.storage.database import Database


@dataclass(frozen=True)
class PeriodPage:
    offer_key: str
    title: str
    offer_revision: int
    items: tuple[Period, ...]
    total: int
    next_position: CatalogPosition | None
    state: SaleState = SaleState.DRAFT


@dataclass(frozen=True)
class PeriodDetails:
    offer_key: str
    title: str
    offer_revision: int
    period: Period
    state: SaleState = SaleState.DRAFT
    neighbors: Neighbors = Neighbors()


async def _label(
    connection: aiosqlite.Connection, key: str, state: SaleState | None = SaleState.DRAFT
) -> aiosqlite.Row:
    async with connection.execute(
        "SELECT key,title,revision,state FROM catalog_offers WHERE key=? "
        "AND (? IS NULL OR state=?)",
        (key, state, state),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise CatalogUnavailable()
    return row


class PeriodQueries:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def title(self, key: str) -> str:
        identifier = draft_store.KEY.validate_python(key)
        async with self.database.connect() as connection:
            return str((await _label(connection, identifier, None))["title"])

    async def page(
        self, key: str, *, limit: int = 10, after: CatalogPosition | None = None
    ) -> PeriodPage:
        return await self._page(key, SaleState.DRAFT, limit=limit, after=after)

    async def offer_page(
        self, key: str, *, limit: int = 10, after: CatalogPosition | None = None
    ) -> PeriodPage:
        return await self._page(key, None, limit=limit, after=after)

    async def _page(
        self, key: str, state: SaleState | None, *, limit: int, after: CatalogPosition | None
    ) -> PeriodPage:
        identifier = draft_store.KEY.validate_python(key)
        page_limit(limit)
        where = ""
        args: tuple[int | str, ...] = ()
        if after is not None:
            where = " AND (position>? OR (position=? AND key>?))"
            args = (after.position, after.position, after.key)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            offer = await _label(connection, identifier, state)
            async with connection.execute(
                "SELECT COUNT(*) FROM catalog_periods WHERE offer_key=?", (identifier,)
            ) as cursor:
                counted = await cursor.fetchone()
            async with connection.execute(
                "SELECT * FROM catalog_periods WHERE offer_key=?"
                + where
                + " ORDER BY position,key LIMIT ?",
                (identifier, *args, limit + 1),
            ) as cursor:
                rows = list(await cursor.fetchall())
        if counted is None:
            raise RuntimeError("Period count is unavailable")
        items = tuple(catalog_rows.period(row) for row in rows[:limit])
        last = items[-1] if len(rows) > limit else None
        return PeriodPage(
            identifier,
            offer["title"],
            offer["revision"],
            items,
            counted[0],
            CatalogPosition(last.position, last.key) if last else None,
            SaleState(offer["state"]),
        )

    async def details(self, key: str, period_key: str) -> PeriodDetails:
        return await self._details(key, period_key, SaleState.DRAFT)

    async def offer_details(self, key: str, period_key: str) -> PeriodDetails:
        return await self._details(key, period_key, None)

    async def _details(self, key: str, period_key: str, state: SaleState | None) -> PeriodDetails:
        identifier, selected = (
            draft_store.KEY.validate_python(key),
            draft_store.KEY.validate_python(period_key),
        )
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            offer = await _label(connection, identifier, state)
            async with connection.execute(
                "SELECT * FROM catalog_periods WHERE offer_key=? AND key=?", (identifier, selected)
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                raise CatalogUnavailable()
            adjacent = await neighbors(connection, selected, row["position"], offer_key=identifier)
        return PeriodDetails(
            identifier,
            offer["title"],
            offer["revision"],
            catalog_rows.period(row),
            SaleState(offer["state"]),
            adjacent,
        )
