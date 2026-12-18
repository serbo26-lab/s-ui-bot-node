"""A saved reply may replace only its original card or its own inline controls."""

from datetime import datetime

import aiosqlite
from aiogram.types import Message

from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.forms.interaction import ModeCheck
from sui_bot.support.forms.models import Form, FormKind


async def source_token(
    connection: aiosqlite.Connection,
    form_id: str,
    actor_id: int,
    origin: str,
    message_id: int,
) -> str:
    async with connection.execute(
        "SELECT n.active_token FROM navigation_messages n WHERE n.actor_id=? "
        "AND n.chat_id=? AND n.message_id=?",
        (actor_id, actor_id, message_id),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise NavigationUnavailable()
    current = str(row[0])
    if current == origin:
        return current
    async with connection.execute(
        "SELECT 1 FROM support_form_ui u JOIN support_forms f ON f.id=u.form_id "
        "JOIN navigation_views v ON v.token=u.prompt_token WHERE f.id=? AND f.actor_id=? "
        "AND f.origin_token=? AND v.token=? AND v.parent_token=? AND v.actor_id=f.actor_id "
        "AND v.message_id=? AND json_extract(v.state_json,'$.params.inline')=1 "
        "AND json_extract(v.state_json,'$.params.form_id')=f.id AND v.closed_at IS NULL",
        (form_id, actor_id, origin, current, origin, message_id),
    ) as cursor:
        if await cursor.fetchone() is None:
            raise NavigationUnavailable()
    return current


async def matches_prompt(
    conn: aiosqlite.Connection, form: Form, message: Message, now: datetime
) -> bool:
    """Reject explicit replies to a different prompt and drafts sent before acknowledgment."""
    quoted = message.reply_to_message
    if message.external_reply is not None or (quoted and quoted.chat.id != form.actor_id):
        return False
    public = form.requires_admin and form.kind == FormKind.REPLY
    if quoted is None and not public:
        return True
    async with conn.execute(
        "SELECT v.message_id,s.phase,s.result_message_id,s.not_before FROM support_form_ui u "
        "JOIN navigation_views v ON v.token=u.prompt_token "
        "JOIN navigation_messages m ON m.active_token=v.token AND m.actor_id=v.actor_id "
        "AND m.message_id=v.message_id AND m.chat_id=v.actor_id "
        "LEFT JOIN telegram_delivery_jobs j ON j.scope='support.form_controls' "
        "AND j.reference=v.token AND j.recipient_id=v.actor_id "
        "LEFT JOIN telegram_delivery_steps s ON s.job_id=j.id AND s.ordinal=0 "
        "WHERE u.form_id=? AND v.actor_id=? AND v.parent_token=? AND v.requires_admin=? "
        "AND v.closed_at IS NULL AND v.expires_at>? "
        "AND json_extract(v.state_json,'$.params.form_id')=u.form_id",
        (form.id, form.actor_id, form.origin_token, form.requires_admin, to_timestamp(now)),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None or (quoted is not None and row[0] != quoted.message_id):
        return False
    # For completed edits the delivery runner stores the acknowledgment time in not_before.
    # A Telegram timestamp rounded down to the same second cannot prove the ordering.
    return not public or (
        row[1] == "done" and row[0] == row[2] and to_timestamp(message.date) > row[3]
    )


def confirmed_mode(message: Message) -> ModeCheck:
    async def check(conn: aiosqlite.Connection, form: Form, now: datetime) -> bool:
        group = message.media_group_id
        if group is None:
            return await matches_prompt(conn, form, message, now)
        key = (form.actor_id, group)
        if await conn.execute_fetchall(
            "SELECT 1 FROM support_rejected_groups WHERE actor_id=? AND group_id=?", key
        ):
            return False
        if await matches_prompt(conn, form, message, now):
            return True
        await conn.execute(
            "INSERT INTO support_rejected_groups(actor_id,group_id) VALUES(?,?)", key
        )
        return False

    return check
