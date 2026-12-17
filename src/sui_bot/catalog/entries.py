"""One snapshot decoder for draft, hidden and published commercial offers."""

import aiosqlite

from sui_bot.catalog import draft_store, rows
from sui_bot.catalog.models import CatalogUnavailable, Offer, SaleState
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import from_timestamp


async def require(
    connection: aiosqlite.Connection, key: str, *, state: SaleState | None = None
) -> aiosqlite.Row:
    identifier = draft_store.KEY.validate_python(key)
    async with connection.execute(
        "SELECT * FROM catalog_offers WHERE key=?", (identifier,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None or (state is not None and row["state"] != state):
        raise CatalogUnavailable()
    return row


async def load(
    connection: aiosqlite.Connection, key: str, *, state: SaleState | None = None
) -> Offer:
    row = await require(connection, key, state=state)
    identifier = row["key"]
    async with connection.execute(
        "SELECT * FROM catalog_periods WHERE offer_key=? ORDER BY position,key", (identifier,)
    ) as cursor:
        periods = tuple(rows.period(item) for item in await cursor.fetchall())
    return Offer(
        identifier,
        rows.metadata(row),
        row["revision"],
        row["position"],
        periods,
        from_timestamp(row["created_at"]),
        from_timestamp(row["updated_at"]),
        SaleState(row["state"]),
    )


class CatalogEntries:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def get(self, key: str) -> Offer:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            return await load(connection, key)
