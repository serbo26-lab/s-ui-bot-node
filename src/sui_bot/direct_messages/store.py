"""Transaction-local form access; sent-operation receipts outlive navigation expiry."""

from typing import cast

import aiosqlite

from sui_bot.content.codec import decode_text
from sui_bot.direct_messages.models import DirectMessageUnavailable, Form, Phase, Recipient
from sui_bot.interaction.models import InputContext
from sui_bot.storage.timestamps import from_timestamp

FEATURE = "admin.direct_message"
SCOPE = "admin.direct_message"


async def find(
    connection: aiosqlite.Connection, form_id: str, actor_id: int, timestamp: int
) -> Form:
    async with connection.execute(
        "SELECT * FROM direct_message_forms WHERE id=? AND actor_id=? "
        "AND phase<>'cancelled' AND (phase='saved' OR expires_at>?)",
        (form_id, actor_id, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise DirectMessageUnavailable()
    recipient = (
        Recipient(row["recipient_id"], row["recipient_username"])
        if row["recipient_id"] is not None
        else None
    )
    return Form(
        row["id"],
        row["actor_id"],
        row["origin_token"],
        row["revision"],
        cast(Phase, row["phase"]),
        row["query"],
        recipient,
        decode_text(row["body_text"], row["entities_json"]),
        from_timestamp(row["expires_at"]),
        row["saved_from_revision"],
        row["delivery_job"],
    )


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await connection.execute(
        "UPDATE direct_message_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase NOT IN ('saved','cancelled')",
        (context.reference, context.actor_id),
    )


async def select_recipient(
    connection: aiosqlite.Connection, form_id: str, recipient: Recipient
) -> None:
    await connection.execute(
        "UPDATE direct_message_forms SET phase='body',recipient_id=?,recipient_username=?,"
        "revision=revision+1 WHERE id=?",
        (recipient.telegram_id, recipient.username, form_id),
    )
