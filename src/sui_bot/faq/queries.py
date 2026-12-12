"""Shared page projection and ancestor visibility query."""

import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import aiosqlite

from sui_bot.content.codec import decode_text
from sui_bot.faq.models import Entry, FaqConflict, FaqInvalid, FaqUnavailable
from sui_bot.faq.validation import validate_id
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import from_timestamp

ENTRY_SELECT = """SELECT e.*,t.text AS title,b.text AS body,b.entities_json AS body_entities
    FROM faq_entries e JOIN content t ON t.key=e.title_key AND t.deleted=0
    JOIN content b ON b.key=e.body_key AND b.deleted=0 """
BRANCH = """WITH RECURSIVE branch(id) AS (
    SELECT id FROM faq_entries WHERE id=?
    UNION SELECT e.id FROM faq_entries e JOIN branch b ON e.parent_id=b.id
) """


def entry_from_row(row: aiosqlite.Row) -> Entry:
    return Entry(
        row["id"],
        row["parent_id"],
        row["title"],
        decode_text(row["body"], row["body_entities"]),
        row["url"],
        bool(row["enabled"]),
        row["sort_order"],
        from_timestamp(row["created_at"]),
        from_timestamp(row["updated_at"]),
    )


async def revision(connection: aiosqlite.Connection) -> int:
    async with connection.execute("SELECT revision FROM faq_meta WHERE singleton=1") as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise RuntimeError("FAQ metadata is missing")
    return int(row[0])


async def get_entry(
    connection: aiosqlite.Connection, entry_id: int, *, hidden: bool = False
) -> Entry:
    validate_id(entry_id)
    async with connection.execute(ENTRY_SELECT + "WHERE e.id=?", (entry_id,)) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise FaqUnavailable()
    if not hidden:
        async with connection.execute(
            """WITH RECURSIVE ancestors(id,parent_id,enabled,url) AS (
                SELECT id,parent_id,enabled,url FROM faq_entries WHERE id=?
                UNION SELECT e.id,e.parent_id,e.enabled,e.url FROM faq_entries e
                JOIN ancestors a ON e.id=a.parent_id
            ) SELECT MIN(enabled),COUNT(CASE WHEN id=0 THEN 1 END),
                COUNT(CASE WHEN id<>? AND url IS NOT NULL THEN 1 END) FROM ancestors""",
            (entry_id, entry_id),
        ) as cursor:
            visible = await cursor.fetchone()
        if visible is None or visible[0] != 1 or visible[1] != 1 or visible[2] != 0:
            raise FaqUnavailable()
    return entry_from_row(row)


@asynccontextmanager
async def changing(
    database: Database, expected_revision: int
) -> AsyncIterator[aiosqlite.Connection]:
    try:
        async with (
            database.transaction() as connection,
            change_in(connection, expected_revision),
        ):
            yield connection
    except sqlite3.IntegrityError:
        raise FaqInvalid() from None


@asynccontextmanager
async def change_in(
    connection: aiosqlite.Connection, expected_revision: int
) -> AsyncIterator[None]:
    if type(expected_revision) is not int or expected_revision < 1:
        raise ValueError("FAQ revision must be a positive integer")
    if not connection.in_transaction:
        raise RuntimeError("FAQ writes require an existing transaction")
    try:
        # Reserve the revision in the caller's transaction. Any write failure
        # rolls it back together with the content and the optional edit receipt.
        cursor = await connection.execute(
            "UPDATE faq_meta SET revision=revision+1 WHERE singleton=1 AND revision=?",
            (expected_revision,),
        )
        if cursor.rowcount != 1:
            raise FaqConflict()
        yield
    except sqlite3.IntegrityError:
        raise FaqInvalid() from None
