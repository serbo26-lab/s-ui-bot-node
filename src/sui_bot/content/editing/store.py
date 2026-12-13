"""Text staging and saved receipts participate in the caller's input transaction."""

import re
from datetime import datetime

import aiosqlite

from sui_bot.content.codec import decode_text, encode_entities
from sui_bot.content.editing.models import TextEditUnavailable, TextForm
from sui_bot.content.models import RichText
from sui_bot.content.templates import TEMPLATES, TextTemplate
from sui_bot.identifiers import positive
from sui_bot.interaction.models import InputContext
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


def template(key: str) -> TextTemplate:
    try:
        return TEMPLATES[key]
    except KeyError:
        raise TextEditUnavailable() from None


async def find(
    connection: aiosqlite.Connection, form_id: str, actor_id: int, timestamp: int
) -> TextForm:
    positive(actor_id)
    if not re.fullmatch(r"[0-9a-f]{32}", form_id):
        raise TextEditUnavailable()
    async with connection.execute(
        "SELECT * FROM content_edit_forms WHERE id=? AND actor_id=? AND "
        "(phase='saved' OR (phase IN ('input','preview') AND expires_at>?))",
        (form_id, actor_id, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise TextEditUnavailable()
    return TextForm(
        row["id"],
        row["actor_id"],
        row["origin_token"],
        row["content_key"],
        row["base_revision"],
        row["revision"],
        row["phase"],
        decode_text(row["value_text"], row["entities_json"]),
        from_timestamp(row["expires_at"]),
        row["saved_from_revision"],
    )


async def preview(
    connection: aiosqlite.Connection, form: TextForm, value: RichText, *, now: datetime
) -> TextForm:
    validated = template(form.content_key).validate(value)
    await connection.execute(
        "UPDATE content_edit_forms SET phase='preview',value_text=?,entities_json=?,"
        "revision=revision+1 WHERE id=?",
        (validated.text, encode_entities(validated), form.id),
    )
    return await find(connection, form.id, form.actor_id, to_timestamp(now))


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await connection.execute(
        "UPDATE content_edit_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase IN ('input','preview')",
        (context.reference, context.actor_id),
    )
