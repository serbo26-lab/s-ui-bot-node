"""Read and append facts inside the caller's short bot transaction."""

import aiosqlite

from sui_bot.restrictions.models import Event
from sui_bot.storage.timestamps import from_timestamp


def event(row: aiosqlite.Row) -> Event:
    return Event(
        row["revision"],
        row["telegram_id"],
        row["actor_id"],
        bool(row["blocked"]),
        row["reason"],
        from_timestamp(row["created_at"]),
    )


async def last(connection: aiosqlite.Connection, telegram_id: int) -> Event | None:
    async with connection.execute(
        "SELECT * FROM customer_restrictions WHERE telegram_id=? ORDER BY revision DESC LIMIT 1",
        (telegram_id,),
    ) as cursor:
        row = await cursor.fetchone()
    return event(row) if row is not None else None


async def receipt(connection: aiosqlite.Connection, command_id: str) -> Event | None:
    async with connection.execute(
        "SELECT * FROM customer_restrictions WHERE command_id=?", (command_id,)
    ) as cursor:
        row = await cursor.fetchone()
    return event(row) if row is not None else None


async def history(
    connection: aiosqlite.Connection, telegram_id: int, before: int, limit: int
) -> tuple[Event, ...]:
    async with connection.execute(
        "SELECT * FROM customer_restrictions WHERE telegram_id=? AND (?=0 OR revision<?) "
        "ORDER BY revision DESC LIMIT ?",
        (telegram_id, before, before, limit),
    ) as cursor:
        return tuple(event(row) for row in await cursor.fetchall())
