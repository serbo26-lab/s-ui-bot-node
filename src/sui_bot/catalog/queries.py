"""Bounded administrative projections; list reads never fetch every period or description."""

from dataclasses import dataclass

from sui_bot.catalog import draft_store, entries
from sui_bot.catalog import rows as catalog_rows
from sui_bot.catalog.models import MIN_PRICE_MINOR, OfferMetadata, SaleState
from sui_bot.catalog.ordering import Neighbors, neighbors
from sui_bot.features import store as features
from sui_bot.features.models import Feature
from sui_bot.storage.database import Database


@dataclass(frozen=True)
class CatalogPosition:
    position: int
    key: str

    def __post_init__(self) -> None:
        if type(self.position) is not int or not 0 <= self.position <= 9_223_372_036_854_775_807:
            raise ValueError("Invalid catalog position")
        draft_store.KEY.validate_python(self.key)


@dataclass(frozen=True)
class Summary:
    key: str
    title: str
    revision: int
    position: int
    period_count: int
    state: SaleState = SaleState.DRAFT
    available_periods: int = 0
    group_name: str | None = None


@dataclass(frozen=True)
class Page:
    items: tuple[Summary, ...]
    total: int
    next_position: CatalogPosition | None


@dataclass(frozen=True)
class OfferHeader:
    key: str
    metadata: OfferMetadata
    revision: int
    period_count: int
    state: SaleState = SaleState.DRAFT
    available_periods: int = 0
    group_name: str | None = None
    neighbors: Neighbors = Neighbors()


def page_limit(limit: int) -> None:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Catalog pages require between one and one hundred rows")


class CatalogQueries:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def drafts(self, *, limit: int = 10, after: CatalogPosition | None = None) -> Page:
        return await self._page(SaleState.DRAFT, limit=limit, after=after)

    async def offers(self, *, limit: int = 10, after: CatalogPosition | None = None) -> Page:
        return await self._page(None, limit=limit, after=after)

    async def saleable(
        self, panel_key: str | None, *, limit: int = 10, after: CatalogPosition | None = None
    ) -> Page:
        if panel_key is None:
            return Page((), 0, None)
        return await self._page(SaleState.PUBLISHED, limit=limit, after=after, panel_key=panel_key)

    async def _page(
        self,
        state: SaleState | None,
        *,
        limit: int,
        after: CatalogPosition | None,
        panel_key: str | None = None,
    ) -> Page:
        page_limit(limit)
        selected = "o.state=?" if state is not None else "1=1"
        position = ""
        selected_args: tuple[int | str, ...] = (state.value,) if state is not None else ()
        if panel_key is not None:
            selected += (
                " AND EXISTS (SELECT 1 FROM catalog_native_group_bindings b "
                "WHERE b.offer_key=o.key AND b.panel_key=?) "
                "AND EXISTS (SELECT 1 FROM catalog_periods p "
                "WHERE p.offer_key=o.key AND p.enabled=1 AND p.price_minor>=?)"
            )
            selected_args += (panel_key, MIN_PRICE_MINOR)
        args = selected_args
        if after is not None:
            position = " AND (o.position>? OR (o.position=? AND o.key>?))"
            args = (*selected_args, after.position, after.position, after.key)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            if panel_key is not None and not (await features.snapshot(connection)).enabled(
                Feature.CATALOG
            ):
                return Page((), 0, None)
            async with connection.execute(
                "SELECT COUNT(*) FROM catalog_offers o WHERE " + selected, selected_args
            ) as cursor:
                counted = await cursor.fetchone()
            async with connection.execute(
                "SELECT o.key,o.title,o.position,o.revision,o.state,b.group_name,"
                "(SELECT COUNT(*) FROM catalog_periods p "
                "WHERE p.offer_key=o.key) AS periods,"
                "(SELECT COUNT(*) FROM catalog_periods p "
                "WHERE p.offer_key=o.key AND p.enabled=1 AND p.price_minor>=?) AS available "
                "FROM catalog_offers o LEFT JOIN catalog_native_group_bindings b "
                "ON b.offer_key=o.key WHERE "
                + selected
                + position
                + " ORDER BY o.position,o.key LIMIT ?",
                (MIN_PRICE_MINOR, *args, limit + 1),
            ) as cursor:
                rows = list(await cursor.fetchall())
        if counted is None:
            raise RuntimeError("Catalog count is unavailable")
        items = tuple(
            Summary(
                r["key"],
                r["title"],
                r["revision"],
                r["position"],
                r["periods"],
                SaleState(r["state"]),
                available_periods=r["available"],
                group_name=r["group_name"],
            )
            for r in rows[:limit]
        )
        last = items[-1] if len(rows) > limit else None
        return Page(items, counted[0], CatalogPosition(last.position, last.key) if last else None)

    async def header(self, key: str) -> OfferHeader:
        return await self._header(key, SaleState.DRAFT)

    async def offer_header(self, key: str) -> OfferHeader:
        return await self._header(key, None)

    async def _header(self, key: str, state: SaleState | None) -> OfferHeader:
        identifier = draft_store.KEY.validate_python(key)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            row = await entries.require(connection, identifier, state=state)
            async with connection.execute(
                "SELECT COUNT(*),COUNT(*) FILTER (WHERE enabled=1 AND price_minor>=?),"
                "(SELECT group_name FROM catalog_native_group_bindings WHERE offer_key=?) "
                "FROM catalog_periods WHERE offer_key=?",
                (MIN_PRICE_MINOR, identifier, identifier),
            ) as cursor:
                counted = await cursor.fetchone()
            adjacent = await neighbors(connection, identifier, row["position"])
        if counted is None:
            raise RuntimeError("Catalog period count is unavailable")
        return OfferHeader(
            identifier,
            catalog_rows.metadata(row),
            row["revision"],
            counted[0],
            SaleState(row["state"]),
            available_periods=counted[1],
            group_name=counted[2],
            neighbors=adjacent,
        )
