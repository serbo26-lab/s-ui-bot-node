"""Connection-scoped decoding, ordering and strict input identifiers."""

import re

import aiosqlite

from sui_bot.interaction.models import InputContext, InputUnavailable, Target
from sui_bot.storage.timestamps import from_timestamp, to_timestamp

DAY = 86_400_000_000


def identifier(value: int) -> None:
    if type(value) is not int or not 1 <= value <= 9_223_372_036_854_775_807:
        raise ValueError("Invalid input actor or source update identifier")


def feature_name(value: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", value):
        raise ValueError("Invalid input feature name")


def validate_target[T](target: Target[T], timestamp: int) -> None:
    if (
        not target.reference
        or len(target.reference) > 128
        or any(ord(char) < 32 or ord(char) == 127 for char in target.reference)
        or type(target.awaiting) is not bool
        or not timestamp < to_timestamp(target.expires_at) <= timestamp + DAY
    ):
        raise ValueError("Invalid input target or lifetime")


async def load(connection: aiosqlite.Connection, actor_id: int) -> InputContext | None:
    async with connection.execute(
        "SELECT * FROM input_contexts WHERE actor_id=?", (actor_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    return InputContext(
        row["id"],
        row["actor_id"],
        row["feature"],
        row["reference"],
        bool(row["awaiting"]),
        row["after_update_id"],
        from_timestamp(row["created_at"]),
        from_timestamp(row["expires_at"]),
    )


async def guard(
    connection: aiosqlite.Connection, actor_id: int, update_id: int, timestamp: int
) -> None:
    async with connection.execute(
        "SELECT update_id,observed_at FROM input_cursors WHERE actor_id=?", (actor_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is not None and row["observed_at"] > timestamp - DAY and update_id <= row["update_id"]:
        raise InputUnavailable()


async def advance(
    connection: aiosqlite.Connection, actor_id: int, update_id: int, timestamp: int
) -> None:
    await connection.execute(
        "INSERT INTO input_cursors(actor_id,update_id,observed_at) VALUES(?,?,?) "
        "ON CONFLICT(actor_id) DO UPDATE SET update_id=excluded.update_id,"
        "observed_at=excluded.observed_at",
        (actor_id, update_id, timestamp),
    )
