"""Draft reads and input cancellation reuse the shared coordinator transaction."""

from typing import cast

import aiosqlite

from sui_bot.broadcasts.audiences import Audience
from sui_bot.broadcasts.codec import decode_body, decode_buttons, decode_selection
from sui_bot.broadcasts.models import BroadcastUnavailable, Form, Phase
from sui_bot.interaction.models import InputContext
from sui_bot.storage.timestamps import from_timestamp

FEATURE = "admin.broadcast"
SCOPE = "admin.broadcast"
PREVIEW = "admin.broadcast.preview"


async def find(connection: aiosqlite.Connection, form_id: str, actor: int, timestamp: int) -> Form:
    async with connection.execute(
        "SELECT * FROM broadcast_forms WHERE id=? AND actor_id=? AND phase<>'cancelled' "
        "AND (phase='saved' OR expires_at>?)",
        (form_id, actor, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise BroadcastUnavailable()
    return Form(
        row["id"],
        row["actor_id"],
        row["origin_token"],
        row["revision"],
        cast(Phase, row["phase"]),
        Audience(row["audience"]),
        decode_body(row["body_json"]),
        decode_buttons(row["buttons_json"]),
        decode_selection(row["selection_json"]),
        row["preview_job"],
        from_timestamp(row["expires_at"]),
        row["saved_from_revision"],
    )


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await connection.execute(
        "UPDATE broadcast_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase NOT IN ('saved','cancelled')",
        (context.reference, context.actor_id),
    )
