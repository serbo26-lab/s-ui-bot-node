"""Shared row decoding and owner/revision guards for FAQ editing."""

import re

import aiosqlite

from sui_bot.content.codec import decode_text
from sui_bot.faq.editing.models import DraftUnavailable, EditDraft, EditField, EditKind, EditPhase
from sui_bot.storage.timestamps import from_timestamp


def positive_id(value: int, *, zero: bool = False) -> None:
    if type(value) is not int or not (0 if zero else 1) <= value <= 9_223_372_036_854_775_807:
        raise ValueError("Invalid positive editing identifier")


def from_row(row: aiosqlite.Row) -> EditDraft:
    return EditDraft(
        row["id"],
        row["actor_id"],
        EditKind(row["kind"]),
        row["target_id"],
        row["parent_id"],
        row["title"],
        decode_text(row["body"], row["entities_json"]),
        row["url"],
        bool(row["enabled"]),
        row["base_revision"],
        row["revision"],
        EditPhase(row["phase"]),
        EditField(row["input_field"]) if row["input_field"] is not None else None,
        row["after_message_id"],
        row["origin_token"],
        from_timestamp(row["expires_at"]),
        row["result_id"],
        row["saved_from_revision"],
    )


async def find(
    connection: aiosqlite.Connection, draft_id: str, actor_id: int, timestamp: int
) -> EditDraft:
    positive_id(actor_id)
    if not re.fullmatch(r"[0-9a-f]{32}", draft_id):
        raise DraftUnavailable()
    async with connection.execute(
        "SELECT * FROM faq_edit_drafts WHERE id=? AND actor_id=? "
        "AND (phase='saved' OR (phase IN ('input','preview') AND expires_at>?))",
        (draft_id, actor_id, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise DraftUnavailable()
    return from_row(row)


def expect(draft: EditDraft, expected_revision: int, *phases: EditPhase) -> None:
    positive_id(expected_revision)
    if draft.revision != expected_revision or draft.phase not in phases:
        raise DraftUnavailable()


def field_allowed(draft_kind: EditKind, selected: EditField) -> None:
    if draft_kind == EditKind.ROOT and selected != EditField.BODY:
        raise ValueError("Only the root body is editable")
    if draft_kind == EditKind.CREATE_PAGE and selected == EditField.URL:
        raise ValueError("A page draft cannot turn into a link draft")


async def cancel_active(connection: aiosqlite.Connection, draft_id: str, actor_id: int) -> None:
    await connection.execute(
        "UPDATE faq_edit_drafts SET phase='cancelled',input_field=NULL,revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase IN ('input','preview')",
        (draft_id, actor_id),
    )
