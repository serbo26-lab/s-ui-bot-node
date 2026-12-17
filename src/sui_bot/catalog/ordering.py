"""Move a reviewed offer or period by one place in its current list."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import aiosqlite

from sui_bot.catalog import draft_store
from sui_bot.catalog.models import CatalogConflict
from sui_bot.identifiers import SQLITE_INTEGER_MAX
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp


class Direction(StrEnum):
    UP = "move_up"
    DOWN = "move_down"


@dataclass(frozen=True)
class Neighbors:
    previous: str | None = None
    next: str | None = None


def scope(offer_key: str | None) -> tuple[str, str, tuple[str, ...]]:
    if offer_key is None:
        return "catalog_offers", "", ()
    return "catalog_periods", "offer_key=? AND ", (offer_key,)


async def neighbors(
    connection: aiosqlite.Connection, key: str, position: int, *, offer_key: str | None = None
) -> Neighbors:
    table, where, args = scope(offer_key)
    adjacent: list[str | None] = []
    for comparison, order in (("<", "DESC"), (">", "ASC")):
        async with connection.execute(
            f"SELECT key FROM {table} WHERE {where}(position,key){comparison}(?,?) "
            f"ORDER BY position {order},key {order} LIMIT 1",
            (*args, position, key),
        ) as cursor:
            row = await cursor.fetchone()
        adjacent.append(row["key"] if row is not None else None)
    return Neighbors(*adjacent)


def moved_positions(
    rows: list[aiosqlite.Row], key: str, direction: Direction, neighbor: str
) -> list[tuple[int, str]]:
    keys = [row["key"] for row in rows]
    if key not in keys:
        raise CatalogConflict()
    current = keys.index(key)
    target = current + (-1 if direction is Direction.UP else 1)
    if not 0 <= target < len(keys) or keys[target] != neighbor:
        raise CatalogConflict()
    positions = [row["position"] for row in rows]
    keys[current], keys[target] = keys[target], keys[current]
    if positions.count(positions[current]) > 1 or positions.count(positions[target]) > 1:
        # Older lists can have tied positions. Normalize on a move through a tie.
        positions = list(range(len(keys)))
    before = {row["key"]: row["position"] for row in rows}
    revisions = {row["key"]: row["revision"] for row in rows}
    changed = [
        (position, identifier)
        for position, identifier in zip(positions, keys, strict=True)
        if before[identifier] != position
    ]
    if any(revisions[identifier] == SQLITE_INTEGER_MAX for _, identifier in changed):
        raise CatalogConflict()
    return changed


class CatalogOrdering:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def move(
        self,
        origin: View,
        offer_key: str,
        revision: int,
        direction: Direction,
        neighbor: str,
        *,
        now: datetime,
        period_key: str | None = None,
    ) -> None:
        if not origin.requires_admin:
            raise NavigationUnavailable()
        async with self.database.transaction() as connection:
            await require_current(connection, origin, now=now)
            offer = await draft_store.require_offer(connection, offer_key)
            if offer["revision"] != revision or revision == SQLITE_INTEGER_MAX:
                raise CatalogConflict()
            period_scope = offer_key if period_key is not None else None
            table, where, args = scope(period_scope)
            async with connection.execute(
                f"SELECT key,position,revision FROM {table} WHERE {where}1=1 ORDER BY position,key",
                args,
            ) as cursor:
                rows = list(await cursor.fetchall())
            positions = moved_positions(rows, period_key or offer_key, direction, neighbor)
            timestamp = to_timestamp(now)
            if period_key is None:
                await connection.executemany(
                    "UPDATE catalog_offers SET position=?,revision=revision+1,"
                    "updated_at=MAX(updated_at,?) WHERE key=?",
                    [(position, timestamp, key) for position, key in positions],
                )
            else:
                await draft_store.touch(connection, offer_key, revision, timestamp)
                await connection.executemany(
                    "UPDATE catalog_periods SET position=?,revision=revision+1 "
                    "WHERE offer_key=? AND key=?",
                    [(position, offer_key, key) for position, key in positions],
                )
