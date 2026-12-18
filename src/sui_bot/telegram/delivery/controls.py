"""Install owner-bound controls only after the shared store confirms every send step."""

from datetime import datetime

import aiosqlite
from aiogram.methods import EditMessageReplyMarkup
from aiogram.types import InlineKeyboardMarkup

from sui_bot.navigation.repository import bind_context
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import DeliveryUnavailable, Job
from sui_bot.telegram.delivery.requests import freeze


async def bind_controls(
    connection: aiosqlite.Connection,
    send_job: str,
    view_token: str,
    markup: InlineKeyboardMarkup,
    scope: str,
    reference: str,
    now: datetime,
    *,
    administrator: bool = False,
) -> tuple[Job, int]:
    sent = await store.job(connection, send_job)
    if sent.phase != "done":
        raise DeliveryUnavailable()
    async with connection.execute(
        "SELECT result_message_id FROM telegram_delivery_steps "
        "WHERE job_id=? AND phase='done' ORDER BY ordinal DESC LIMIT 1",
        (send_job,),
    ) as cursor:
        known = await cursor.fetchone()
    if known is None or known[0] is None:
        raise DeliveryUnavailable()
    message = int(known[0])
    await bind_context(
        connection,
        view_token,
        sent.recipient_id,
        sent.recipient_id,
        message,
        now,
        administrator,
    )
    method = EditMessageReplyMarkup(
        chat_id=sent.recipient_id, message_id=message, reply_markup=markup
    )
    return await store.enqueue(
        connection,
        scope,
        reference,
        sent.recipient_id,
        [freeze(method, sent.recipient_id)],
        now,
    ), message
