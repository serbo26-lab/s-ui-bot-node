"""Form reads authorize the current actor; cancellation never changes a ticket."""

from datetime import datetime

import aiosqlite

from sui_bot.interaction.models import InputContext
from sui_bot.storage.timestamps import from_timestamp
from sui_bot.support.forms.models import Form, FormKind, FormPhase, FormUnavailable
from sui_bot.support.models import Actor
from sui_bot.support.queries import ticket

FEATURE = "support.input"


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await cancel(connection, context.reference, context.actor_id)


async def cancel(connection: aiosqlite.Connection, form_id: str, actor_id: int) -> None:
    await connection.execute(
        "UPDATE support_forms SET phase='cancelled' WHERE id=? AND actor_id=? "
        "AND phase IN ('topic','message')",
        (form_id, actor_id),
    )


async def find(connection: aiosqlite.Connection, form_id: str, actor: Actor, now: datetime) -> Form:
    async with connection.execute("SELECT * FROM support_forms WHERE id=?", (form_id,)) as cursor:
        row = await cursor.fetchone()
    if row is None or row["actor_id"] != actor.user_id:
        raise FormUnavailable()
    form = Form(
        row["id"],
        row["actor_id"],
        FormKind(row["kind"]),
        FormPhase(row["phase"]),
        bool(row["requires_admin"]),
        row["ticket_id"],
        row["subject"],
        row["username"],
        row["origin_token"],
        row["after_message_id"],
        row["result_message_id"],
        row["submitted_message_id"],
        from_timestamp(row["created_at"]),
        from_timestamp(row["expires_at"]),
    )
    if form.requires_admin and not actor.administrator:
        raise FormUnavailable()
    if form.phase in {FormPhase.TOPIC, FormPhase.MESSAGE} and form.expires_at <= now:
        raise FormUnavailable()
    if form.ticket_id is not None:
        await ticket(connection, actor, form.ticket_id)
    return form
