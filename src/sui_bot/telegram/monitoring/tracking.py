"""Only admitted private entry actions are counted; provider and access results are separate."""

import sqlite3
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.dispatcher.flags import get_flag
from aiogram.types import CallbackQuery, TelegramObject, Update

from sui_bot.content.repository import ContentRepository
from sui_bot.monitoring.events import Observations
from sui_bot.monitoring.models import Event, MonitoringUnavailable
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.content import send_text

FLAG = "monitoring_event"


class EntryObservations(BaseMiddleware):
    def __init__(
        self,
        observations: Observations,
        allowed: Callable[[int], bool],
        content: ContentRepository,
        bot: Bot,
    ) -> None:
        self.observations, self.allowed, self.content, self.bot = (
            observations,
            allowed,
            content,
            bot,
        )

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        kind, actor = get_flag(data, FLAG), private_actor(event)
        if not isinstance(kind, Event) or actor is None or not self.allowed(actor.id):
            return await handler(event, data)
        update = data.get("event_update")
        try:
            if not isinstance(update, Update):
                raise MonitoringUnavailable()
            await self.observations.record(kind, actor.id, update.update_id, now=datetime.now(UTC))
        except sqlite3.Error, MonitoringUnavailable:
            # The entry has not run. Do not retry a completed business action for analytics.
            notice = await self.content.get("monitoring.capture_unavailable")
            if isinstance(event, CallbackQuery):
                await event.answer(notice.text, show_alert=True)
            else:
                await send_text(self.bot, actor.id, notice)
            return None
        return await handler(event, data)
