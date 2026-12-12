"""FAQ writes inside an existing, revision-checked application transaction."""

from uuid import uuid4

import aiosqlite

from sui_bot.content.codec import encode_entities
from sui_bot.content.models import RichText
from sui_bot.faq.models import Entry, EntryDraft
from sui_bot.faq.queries import get_entry
from sui_bot.faq.validation import validate_id


async def create_entry(
    connection: aiosqlite.Connection, parent_id: int, draft: EntryDraft, timestamp: int
) -> Entry:
    parent = await get_entry(connection, parent_id, hidden=True)
    if parent.url is not None:
        raise ValueError("FAQ URL buttons cannot be parents")
    key = "faq.entry." + uuid4().hex
    await connection.executemany(
        "INSERT INTO content(key,text,entities_json) VALUES(?,?,?)",
        (
            (key + ".title", draft.title, "[]"),
            (key + ".body", draft.body.text, encode_entities(draft.body)),
        ),
    )
    cursor = await connection.execute(
        "INSERT INTO faq_entries(parent_id,title_key,body_key,url,enabled,sort_order,"
        "created_at,updated_at) SELECT ?,?,?,?,?,COALESCE(MAX(sort_order),0)+10,?,? "
        "FROM faq_entries WHERE parent_id=?",
        (
            parent_id,
            key + ".title",
            key + ".body",
            draft.url,
            draft.enabled,
            timestamp,
            timestamp,
            parent_id,
        ),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("FAQ entry insertion returned no identity")
    return await get_entry(connection, cursor.lastrowid, hidden=True)


async def update_entry(
    connection: aiosqlite.Connection,
    entry_id: int,
    parent_id: int,
    draft: EntryDraft,
    timestamp: int,
) -> Entry:
    validate_id(entry_id)
    if entry_id == 0:
        raise ValueError("Use the FAQ root-content operation")
    await get_entry(connection, entry_id, hidden=True)
    parent = await get_entry(connection, parent_id, hidden=True)
    if parent.url is not None:
        raise ValueError("FAQ URL buttons cannot be parents")
    await connection.execute(
        "UPDATE faq_entries SET parent_id=?,url=?,enabled=?,updated_at=? WHERE id=?",
        (parent_id, draft.url, draft.enabled, timestamp, entry_id),
    )
    await connection.execute(
        "UPDATE content SET text=?,revision=revision+1 WHERE key=("
        "SELECT title_key FROM faq_entries WHERE id=?)",
        (draft.title, entry_id),
    )
    await connection.execute(
        "UPDATE content SET text=?,entities_json=?,revision=revision+1 WHERE key=("
        "SELECT body_key FROM faq_entries WHERE id=?)",
        (draft.body.text, encode_entities(draft.body), entry_id),
    )
    return await get_entry(connection, entry_id, hidden=True)


async def set_root(connection: aiosqlite.Connection, body: RichText, timestamp: int) -> None:
    await connection.execute(
        "UPDATE content SET text=?,entities_json=?,revision=revision+1 WHERE key=("
        "SELECT body_key FROM faq_entries WHERE id=0)",
        (body.text, encode_entities(body)),
    )
    await connection.execute("UPDATE faq_entries SET updated_at=? WHERE id=0", (timestamp,))


async def sibling_ids(connection: aiosqlite.Connection, parent_id: int) -> list[int]:
    async with connection.execute(
        "SELECT id FROM faq_entries WHERE parent_id=? ORDER BY sort_order,id", (parent_id,)
    ) as cursor:
        return [row[0] for row in await cursor.fetchall()]


async def set_order(
    connection: aiosqlite.Connection, identifiers: tuple[int, ...] | list[int], timestamp: int
) -> None:
    await connection.executemany(
        "UPDATE faq_entries SET sort_order=?,updated_at=? WHERE id=?",
        ((index * 10, timestamp, identifier) for index, identifier in enumerate(identifiers)),
    )
