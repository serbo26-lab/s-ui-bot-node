"""Read and append facts inside the caller's short bot transaction."""

import aiosqlite

from sui_bot.restrictions.models import Command, Event, RestrictionConflict, RestrictionUnavailable
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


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


async def apply(connection: aiosqlite.Connection, command: Command) -> Event:
    saved = await receipt(connection, command.command_id)
    if saved is not None:
        if (saved.actor_id, saved.telegram_id, saved.blocked, saved.reason) != (
            command.actor_id,
            command.telegram_id,
            command.blocked,
            command.reason,
        ):
            raise RestrictionConflict()
        return saved
    previous = await last(connection, command.telegram_id)
    if (previous.revision if previous else 0) != command.expected_revision:
        raise RestrictionConflict()
    if bool(previous and previous.blocked) == command.blocked:
        raise RestrictionConflict()
    await connection.execute(
        "INSERT INTO customer_restrictions(command_id,telegram_id,actor_id,blocked,"
        "reason,created_at) VALUES(?,?,?,?,?,?)",
        (
            command.command_id,
            command.telegram_id,
            command.actor_id,
            command.blocked,
            command.reason,
            to_timestamp(command.now),
        ),
    )
    result = await receipt(connection, command.command_id)
    if result is None:
        raise RestrictionUnavailable()
    return result


async def history(
    connection: aiosqlite.Connection, telegram_id: int, before: int, limit: int
) -> tuple[Event, ...]:
    async with connection.execute(
        "SELECT * FROM customer_restrictions WHERE telegram_id=? AND (?=0 OR revision<?) "
        "ORDER BY revision DESC LIMIT ?",
        (telegram_id, before, before, limit),
    ) as cursor:
        return tuple(event(row) for row in await cursor.fetchall())
