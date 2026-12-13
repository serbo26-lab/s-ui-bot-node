"""Bounded administrative projections; list reads never fetch every period or description."""

from dataclasses import dataclass

from sui_bot.catalog import draft_store
from sui_bot.catalog import rows as catalog_rows
from sui_bot.catalog.models import OfferMetadata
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


def page_limit(limit: int) -> None:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Catalog pages require between one and one hundred rows")


class CatalogQueries:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def drafts(self, *, limit: int = 10, after: CatalogPosition | None = None) -> Page:
        page_limit(limit)
        position = ""
        args: tuple[int | str, ...] = ()
        if after is not None:
            position = " AND (o.position>? OR (o.position=? AND o.key>?))"
            args = (after.position, after.position, after.key)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            async with connection.execute(
                "SELECT COUNT(*) FROM catalog_offers WHERE state='draft'"
            ) as cursor:
                counted = await cursor.fetchone()
            async with connection.execute(
                "SELECT o.key,o.title,o.position,o.revision,"
                "(SELECT COUNT(*) FROM catalog_periods p "
                "WHERE p.offer_key=o.key) AS periods FROM catalog_offers o WHERE o.state='draft'"
                + position
                + " ORDER BY o.position,o.key LIMIT ?",
                (*args, limit + 1),
            ) as cursor:
                rows = list(await cursor.fetchall())
        if counted is None:
            raise RuntimeError("Catalog count is unavailable")
        items = tuple(
            Summary(r["key"], r["title"], r["revision"], r["position"], r["periods"])
            for r in rows[:limit]
        )
        last = items[-1] if len(rows) > limit else None
        return Page(items, counted[0], CatalogPosition(last.position, last.key) if last else None)

    async def header(self, key: str) -> OfferHeader:
        identifier = draft_store.KEY.validate_python(key)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            row = await draft_store.require_draft(connection, identifier)
            async with connection.execute(
                "SELECT COUNT(*) FROM catalog_periods WHERE offer_key=?", (identifier,)
            ) as cursor:
                counted = await cursor.fetchone()
        if counted is None:
            raise RuntimeError("Catalog period count is unavailable")
        return OfferHeader(
            identifier,
            catalog_rows.metadata(row),
            row["revision"],
            counted[0],
        )
