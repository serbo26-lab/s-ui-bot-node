"""Publish a draft and its replay receipt in the same SQLite transaction."""

import aiosqlite

from sui_bot.faq import writes
from sui_bot.faq.editing.models import (
    DraftUnavailable,
    EditDraft,
    EditKind,
    EditPhase,
    SaveReceipt,
)
from sui_bot.faq.editing.store import expect, positive_id
from sui_bot.faq.models import EntryDraft
from sui_bot.faq.queries import change_in


async def save(
    connection: aiosqlite.Connection, draft: EditDraft, expected_revision: int, timestamp: int
) -> SaveReceipt:
    positive_id(expected_revision)
    if draft.phase == EditPhase.SAVED:
        if draft.saved_from_revision != expected_revision or draft.result_id is None:
            raise DraftUnavailable()
        return SaveReceipt(draft.result_id, replayed=True)
    expect(draft, expected_revision, EditPhase.PREVIEW)
    async with change_in(connection, draft.base_revision):
        entry_id = await publish(connection, draft, timestamp)
        await connection.execute(
            "UPDATE faq_edit_drafts SET phase='saved',result_id=?,saved_from_revision=?,"
            "revision=revision+1 WHERE id=?",
            (entry_id, expected_revision, draft.id),
        )
    return SaveReceipt(entry_id, replayed=False)


async def publish(connection: aiosqlite.Connection, draft: EditDraft, timestamp: int) -> int:
    if draft.kind == EditKind.ROOT:
        await writes.set_root(connection, draft.body, timestamp)
        return 0
    if draft.parent_id is None:
        raise ValueError("A non-root draft requires a parent")
    if draft.kind == EditKind.CREATE_LINK and draft.url is None:
        raise ValueError("A link draft requires a URL before publication")
    values = EntryDraft(draft.title, draft.body, draft.url, draft.enabled)
    if draft.kind == EditKind.UPDATE:
        if draft.target_id is None:
            raise ValueError("An update draft requires a target")
        entry = await writes.update_entry(
            connection, draft.target_id, draft.parent_id, values, timestamp
        )
    else:
        entry = await writes.create_entry(connection, draft.parent_id, values, timestamp)
    return entry.id
