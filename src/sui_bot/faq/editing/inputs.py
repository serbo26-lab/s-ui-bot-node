"""A message is captured once by the current, explicitly selected input field."""

import aiosqlite

from sui_bot.content.codec import encode_entities
from sui_bot.content.models import RichText
from sui_bot.faq.editing.models import EditDraft, EditField, EditKind, EditPhase
from sui_bot.faq.editing.store import expect, field_allowed, find, from_row, positive_id
from sui_bot.faq.validation import validate_title, validate_url


async def active(
    connection: aiosqlite.Connection, actor_id: int, timestamp: int
) -> EditDraft | None:
    positive_id(actor_id)
    async with connection.execute(
        "SELECT * FROM faq_edit_drafts WHERE actor_id=? "
        "AND phase IN ('input','preview') AND expires_at>?",
        (actor_id, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    return from_row(row) if row is not None else None


async def capture(
    connection: aiosqlite.Connection,
    actor_id: int,
    message_id: int,
    value: RichText,
    timestamp: int,
) -> EditDraft | None:
    positive_id(message_id)
    draft = await active(connection, actor_id, timestamp)
    if draft is None or draft.phase != EditPhase.INPUT or message_id <= draft.after_message_id:
        return None
    title, body, url = draft.title, draft.body, draft.url
    if draft.input_field == EditField.TITLE:
        validate_title(value.text)
        title = value.text
    elif draft.input_field == EditField.URL:
        validate_url(value.text)
        url = value.text
    else:
        body = value
    await connection.execute(
        "UPDATE faq_edit_drafts SET title=?,body=?,entities_json=?,url=?,phase='preview',"
        "input_field=NULL,revision=revision+1,after_message_id=? WHERE id=?",
        (title, body.text, encode_entities(body), url, message_id, draft.id),
    )
    return await find(connection, draft.id, actor_id, timestamp)


async def request_input(
    connection: aiosqlite.Connection,
    draft: EditDraft,
    expected_revision: int,
    selected: EditField,
    after_message_id: int,
    timestamp: int,
) -> EditDraft:
    expect(draft, expected_revision, EditPhase.PREVIEW)
    positive_id(after_message_id, zero=True)
    if not isinstance(selected, EditField):
        raise ValueError("An explicit input field is required")
    field_allowed(draft.kind, selected)
    if draft.kind == EditKind.UPDATE and selected == EditField.URL and draft.url is None:
        raise ValueError("A page editor cannot change its entry type")
    await connection.execute(
        "UPDATE faq_edit_drafts SET phase='input',input_field=?,revision=revision+1,"
        "after_message_id=? WHERE id=?",
        (selected, max(after_message_id, draft.after_message_id), draft.id),
    )
    return await find(connection, draft.id, draft.actor_id, timestamp)


async def empty_body(
    connection: aiosqlite.Connection, draft: EditDraft, expected_revision: int, timestamp: int
) -> EditDraft:
    expect(draft, expected_revision, EditPhase.INPUT, EditPhase.PREVIEW)
    await connection.execute(
        "UPDATE faq_edit_drafts SET body='',entities_json='[]',phase='preview',"
        "input_field=NULL,revision=revision+1 WHERE id=?",
        (draft.id,),
    )
    return await find(connection, draft.id, draft.actor_id, timestamp)
