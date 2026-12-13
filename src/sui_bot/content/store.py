"""Caller-owned content reads and conditional writes shared with atomic editors."""

from dataclasses import dataclass, field

import aiosqlite

from sui_bot.content.codec import decode_text, encode_entities
from sui_bot.content.models import RichText
from sui_bot.identifiers import positive


class ContentConflict(RuntimeError):
    """The current SQL value changed or was deleted after it was read."""


@dataclass(frozen=True)
class ContentSnapshot:
    key: str
    value: RichText = field(repr=False)
    revision: int


async def snapshot(connection: aiosqlite.Connection, key: str) -> ContentSnapshot:
    async with connection.execute(
        "SELECT key,text,entities_json,revision FROM content WHERE key=? AND deleted=0", (key,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise KeyError(key)
    return ContentSnapshot(
        row["key"], decode_text(row["text"], row["entities_json"]), row["revision"]
    )


async def update(
    connection: aiosqlite.Connection, key: str, value: RichText, expected_revision: int
) -> int:
    positive(expected_revision)
    cursor = await connection.execute(
        "UPDATE content SET text=?,entities_json=?,revision=revision+1 "
        "WHERE key=? AND revision=? AND deleted=0",
        (value.text, encode_entities(value), key, expected_revision),
    )
    if cursor.rowcount != 1:
        raise ContentConflict(key)
    return expected_revision + 1
