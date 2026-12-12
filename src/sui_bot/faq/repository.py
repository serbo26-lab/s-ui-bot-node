"""Transactional FAQ tree, with stable IDs and revision-checked administrative writes."""

from datetime import datetime
from uuid import uuid4

from sui_bot.content.codec import encode_entities
from sui_bot.content.models import RichText
from sui_bot.faq.models import Entry, EntryDraft, FaqUnavailable, Page
from sui_bot.faq.queries import (
    BRANCH,
    ENTRY_SELECT,
    changing,
    entry_from_row,
    get_entry,
    revision,
)
from sui_bot.faq.validation import validate_id
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp


class FaqRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def current_revision(self) -> int:
        async with self.database.connect() as connection:
            return await revision(connection)

    async def get(self, entry_id: int, *, hidden: bool = False) -> Entry:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            return await get_entry(connection, entry_id, hidden=hidden)

    async def page(
        self, entry_id: int = 0, *, page: int = 0, limit: int = 10, hidden: bool = False
    ) -> Page:
        if type(page) is not int or not 0 <= page <= 1_000_000:
            raise ValueError("FAQ page index is invalid")
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("FAQ page size must be an integer between 1 and 50")
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            entry = await get_entry(connection, entry_id, hidden=hidden)
            if entry.url is not None:
                raise FaqUnavailable()
            where = "e.parent_id=?" + ("" if hidden else " AND e.enabled=1")
            async with connection.execute(
                "SELECT COUNT(*) FROM faq_entries e WHERE " + where, (entry_id,)
            ) as cursor:
                count = await cursor.fetchone()
            async with connection.execute(
                ENTRY_SELECT + "WHERE " + where + " ORDER BY e.sort_order,e.id LIMIT ? OFFSET ?",
                (entry_id, limit, page * limit),
            ) as cursor:
                children = tuple(entry_from_row(row) for row in await cursor.fetchall())
            current = await revision(connection)
        if count is None:
            raise RuntimeError("FAQ page count is unavailable")
        return Page(entry, children, count[0], page, current)

    async def create(
        self, parent_id: int, draft: EntryDraft, *, expected_revision: int, now: datetime
    ) -> Entry:
        timestamp = to_timestamp(now)
        key = "faq.entry." + uuid4().hex
        async with changing(self.database, expected_revision) as connection:
            parent = await get_entry(connection, parent_id, hidden=True)
            if parent.url is not None:
                raise ValueError("FAQ URL buttons cannot be parents")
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

    async def update(
        self,
        entry_id: int,
        parent_id: int,
        draft: EntryDraft,
        *,
        expected_revision: int,
        now: datetime,
    ) -> Entry:
        validate_id(entry_id)
        if entry_id == 0:
            raise ValueError("Use the FAQ root-content operation")
        timestamp = to_timestamp(now)
        async with changing(self.database, expected_revision) as connection:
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

    async def set_root(self, body: RichText, *, expected_revision: int, now: datetime) -> None:
        timestamp = to_timestamp(now)
        async with changing(self.database, expected_revision) as connection:
            await connection.execute(
                "UPDATE content SET text=?,entities_json=?,revision=revision+1 WHERE key=("
                "SELECT body_key FROM faq_entries WHERE id=0)",
                (body.text, encode_entities(body)),
            )
            await connection.execute("UPDATE faq_entries SET updated_at=? WHERE id=0", (timestamp,))

    async def reorder(
        self,
        parent_id: int,
        ordered_ids: tuple[int, ...],
        *,
        expected_revision: int,
        now: datetime,
    ) -> None:
        for identifier in ordered_ids:
            validate_id(identifier)
        timestamp = to_timestamp(now)
        async with changing(self.database, expected_revision) as connection:
            await get_entry(connection, parent_id, hidden=True)
            async with connection.execute(
                "SELECT id FROM faq_entries WHERE parent_id=? ORDER BY id", (parent_id,)
            ) as cursor:
                actual = tuple(row[0] for row in await cursor.fetchall())
            if sorted(ordered_ids) != list(actual):
                raise ValueError("FAQ ordering must name each current child exactly once")
            await connection.executemany(
                "UPDATE faq_entries SET sort_order=?,updated_at=? WHERE id=?",
                (
                    (index * 10, timestamp, identifier)
                    for index, identifier in enumerate(ordered_ids)
                ),
            )

    async def delete(self, entry_id: int, *, expected_revision: int) -> int:
        validate_id(entry_id)
        if entry_id == 0:
            raise ValueError("Use explicit FAQ clear instead of deleting its root")
        async with changing(self.database, expected_revision) as connection:
            await get_entry(connection, entry_id, hidden=True)
            async with connection.execute(
                BRANCH + "SELECT COUNT(*) FROM branch", (entry_id,)
            ) as cursor:
                count = await cursor.fetchone()
            await connection.execute(
                BRANCH + "UPDATE content SET deleted=1,revision=revision+1 WHERE key IN ("
                "SELECT title_key FROM faq_entries WHERE id IN branch UNION ALL "
                "SELECT body_key FROM faq_entries WHERE id IN branch)",
                (entry_id,),
            )
            await connection.execute(
                BRANCH + "DELETE FROM faq_entries WHERE id IN branch", (entry_id,)
            )
            if count is None:
                raise RuntimeError("FAQ branch count is unavailable")
            return int(count[0])

    async def clear(self, *, expected_revision: int, now: datetime) -> None:
        timestamp = to_timestamp(now)
        async with changing(self.database, expected_revision) as connection:
            await connection.execute(
                "UPDATE content SET deleted=1,revision=revision+1 WHERE key IN ("
                "SELECT title_key FROM faq_entries WHERE id<>0 UNION ALL "
                "SELECT body_key FROM faq_entries WHERE id<>0)"
            )
            await connection.execute("DELETE FROM faq_entries WHERE id<>0")
            await connection.execute("UPDATE faq_routes SET entry_id=NULL")
            await connection.execute(
                "UPDATE content SET text='',entities_json='[]',revision=revision+1 WHERE key IN ("
                "SELECT title_key FROM faq_entries WHERE id=0 UNION ALL "
                "SELECT body_key FROM faq_entries WHERE id=0)"
            )
            await connection.execute("UPDATE faq_entries SET updated_at=? WHERE id=0", (timestamp,))
