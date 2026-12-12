"""Transactional FAQ tree, with stable IDs and revision-checked administrative writes."""

from datetime import datetime

from sui_bot.content.models import RichText
from sui_bot.faq import writes
from sui_bot.faq.models import Entry, EntryDraft, EntrySettings, FaqUnavailable, Page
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

    async def settings(self, entry_id: int) -> EntrySettings:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            entry = await get_entry(connection, entry_id, hidden=True)
            visible = True
            try:
                await get_entry(connection, entry_id)
            except FaqUnavailable:
                visible = False
            identifiers = (
                await writes.sibling_ids(connection, entry.parent_id)
                if entry.parent_id is not None
                else [entry.id]
            )
            index = identifiers.index(entry.id)
            async with connection.execute(
                BRANCH + "SELECT COUNT(*) FROM branch", (entry_id,)
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                raise RuntimeError("FAQ branch count is unavailable")
            return EntrySettings(
                entry,
                await revision(connection),
                visible,
                int(row[0]),
                entry.parent_id is not None and index > 0,
                entry.parent_id is not None and index < len(identifiers) - 1,
            )

    async def set_enabled(
        self, entry_id: int, enabled: bool, *, expected_revision: int, now: datetime
    ) -> None:
        validate_id(entry_id)
        if entry_id == 0 or type(enabled) is not bool:
            raise ValueError("An explicit visibility is required for a non-root FAQ entry")
        async with changing(self.database, expected_revision) as connection:
            await get_entry(connection, entry_id, hidden=True)
            await connection.execute(
                "UPDATE faq_entries SET enabled=?,updated_at=? WHERE id=?",
                (enabled, to_timestamp(now), entry_id),
            )

    async def shift(
        self, entry_id: int, offset: int, *, expected_revision: int, now: datetime
    ) -> None:
        validate_id(entry_id)
        if entry_id == 0 or type(offset) is not int or offset not in {-1, 1}:
            raise ValueError("FAQ shift requires a non-root entry and an adjacent direction")
        async with changing(self.database, expected_revision) as connection:
            entry = await get_entry(connection, entry_id, hidden=True)
            if entry.parent_id is None:
                raise ValueError("A movable FAQ entry requires a parent")
            identifiers = await writes.sibling_ids(connection, entry.parent_id)
            index = identifiers.index(entry_id)
            target = index + offset
            if not 0 <= target < len(identifiers):
                raise ValueError("The FAQ entry is already at the list boundary")
            identifiers[index], identifiers[target] = identifiers[target], identifiers[index]
            await writes.set_order(connection, identifiers, to_timestamp(now))

    async def page(
        self,
        entry_id: int = 0,
        *,
        page: int = 0,
        limit: int = 10,
        hidden: bool = False,
        allow_url: bool = False,
    ) -> Page:
        if type(page) is not int or not 0 <= page <= 1_000_000:
            raise ValueError("FAQ page index is invalid")
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("FAQ page size must be an integer between 1 and 50")
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            entry = await get_entry(connection, entry_id, hidden=hidden)
            if entry.url is not None and not allow_url:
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
        async with changing(self.database, expected_revision) as connection:
            return await writes.create_entry(connection, parent_id, draft, timestamp)

    async def update(
        self,
        entry_id: int,
        parent_id: int,
        draft: EntryDraft,
        *,
        expected_revision: int,
        now: datetime,
    ) -> Entry:
        timestamp = to_timestamp(now)
        async with changing(self.database, expected_revision) as connection:
            return await writes.update_entry(connection, entry_id, parent_id, draft, timestamp)

    async def set_root(self, body: RichText, *, expected_revision: int, now: datetime) -> None:
        timestamp = to_timestamp(now)
        async with changing(self.database, expected_revision) as connection:
            await writes.set_root(connection, body, timestamp)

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
                actual = [row[0] for row in await cursor.fetchall()]
            if sorted(ordered_ids) != actual:
                raise ValueError("FAQ ordering must name each current child exactly once")
            await writes.set_order(connection, ordered_ids, timestamp)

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
