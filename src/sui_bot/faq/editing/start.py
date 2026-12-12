"""Capture a stable editing target without changing the published FAQ."""

from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.content.codec import encode_entities
from sui_bot.content.models import RichText
from sui_bot.faq.editing.models import EditDraft, EditField, EditKind
from sui_bot.faq.editing.store import field_allowed, find, positive_id
from sui_bot.faq.models import Entry, FaqConflict
from sui_bot.faq.queries import get_entry, revision
from sui_bot.storage.timestamps import to_timestamp


async def begin(
    connection: aiosqlite.Connection,
    actor_id: int,
    kind: EditKind,
    *,
    entry_id: int,
    selected: EditField,
    after_message_id: int,
    origin_token: str | None,
    expected_revision: int,
    now: datetime,
) -> EditDraft:
    positive_id(actor_id)
    positive_id(entry_id, zero=True)
    positive_id(after_message_id, zero=True)
    positive_id(expected_revision)
    if not isinstance(kind, EditKind) or not isinstance(selected, EditField):
        raise ValueError("Explicit edit kind and field are required")
    field_allowed(kind, selected)
    if origin_token is not None and (not origin_token or len(origin_token) > 128):
        raise ValueError("Invalid editing origin reference")
    if await revision(connection) != expected_revision:
        raise FaqConflict()
    entry = await get_entry(connection, entry_id, hidden=True)
    target_id, parent_id, title, body, url, enabled = _snapshot(kind, entry, selected)
    timestamp = to_timestamp(now)
    draft_id = uuid4().hex
    async with connection.execute(
        "SELECT COALESCE(MAX(after_message_id),0) FROM faq_edit_drafts WHERE actor_id=?",
        (actor_id,),
    ) as cursor:
        row = await cursor.fetchone()
    if row is not None:
        after_message_id = max(after_message_id, row[0])
    await connection.execute(
        "UPDATE faq_edit_drafts SET phase='superseded',input_field=NULL,revision=revision+1 "
        "WHERE actor_id=? AND phase IN ('input','preview')",
        (actor_id,),
    )
    await connection.execute(
        "INSERT INTO faq_edit_drafts(id,actor_id,kind,target_id,parent_id,title,body,"
        "entities_json,url,enabled,base_revision,revision,phase,input_field,after_message_id,"
        "origin_token,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,1,'input',?,?,?,?,?)",
        (
            draft_id,
            actor_id,
            kind,
            target_id,
            parent_id,
            title,
            body.text,
            encode_entities(body),
            url,
            enabled,
            expected_revision,
            selected,
            after_message_id,
            origin_token,
            timestamp,
            to_timestamp(now + timedelta(hours=1)),
        ),
    )
    return await find(connection, draft_id, actor_id, timestamp)


def _snapshot(
    kind: EditKind, entry: Entry, selected: EditField
) -> tuple[int | None, int | None, str, RichText, str | None, bool]:
    if kind == EditKind.ROOT and entry.id != 0:
        raise ValueError("The root editor requires the root entry")
    if kind == EditKind.UPDATE:
        if entry.id == 0:
            raise ValueError("Use the root editor for the root entry")
        if selected == EditField.URL and entry.url is None:
            raise ValueError("A page editor cannot change its entry type")
    if kind in {EditKind.CREATE_PAGE, EditKind.CREATE_LINK}:
        if entry.url is not None:
            raise ValueError("FAQ URL buttons cannot be parents")
        return None, entry.id, "", RichText(""), None, True
    return entry.id, entry.parent_id, entry.title, entry.body, entry.url, entry.enabled
