"""One read snapshot and idempotent alias import; no subscription enrollment or panel I/O."""

import aiosqlite

from sui_bot.catalog import draft_store
from sui_bot.catalog.markers.models import MARKER, MarkerConflict, Plan
from sui_bot.storage.database import Database


async def add(connection: aiosqlite.Connection, marker: str, offer_key: str) -> None:
    """Share the same collision rule with atomic, bot-only catalog imports."""
    alias, key = MARKER.validate_python(marker), draft_store.KEY.validate_python(offer_key)
    async with connection.execute(
        "SELECT offer_key FROM catalog_plan_markers WHERE marker=?", (alias,)
    ) as cursor:
        known = await cursor.fetchone()
    if known is not None:
        if known[0] != key:
            raise MarkerConflict()
        return
    # Foreign keys reject an unknown offer; this never enrolls a panel client.
    await connection.execute(
        "INSERT INTO catalog_plan_markers(marker,offer_key) VALUES(?,?)", (alias, key)
    )


class CatalogMarkers:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def read(self) -> tuple[Plan, ...]:
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT m.marker,m.offer_key,o.title FROM catalog_plan_markers m "
                "JOIN catalog_offers o ON o.key=m.offer_key ORDER BY m.marker"
            ) as cursor,
        ):
            return tuple(
                Plan(
                    MARKER.validate_python(row["marker"]),
                    draft_store.KEY.validate_python(row["offer_key"]),
                    row["title"],
                )
                for row in await cursor.fetchall()
            )

    async def add(self, marker: str, offer_key: str) -> None:
        async with self.database.transaction() as connection:
            await add(connection, marker, offer_key)
