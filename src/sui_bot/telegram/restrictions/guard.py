"""Restrict incoming private actions; confirmed money never passes through this gate."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.types import CallbackQuery, Message, TelegramObject

from sui_bot.content.repository import ContentRepository
from sui_bot.restrictions.admission import CustomerBlocked, incoming
from sui_bot.restrictions.repository import Restrictions
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.content import send_text
from sui_bot.telegram.copy import SqlCopy


class RestrictionGuard(BaseMiddleware):
    def __init__(self, restrictions: Restrictions, content: ContentRepository, bot: Bot) -> None:
        self.restrictions, self.copy, self.bot = restrictions, SqlCopy(content), bot

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, Message) and event.successful_payment is not None:
            return await handler(event, data)
        actor = private_actor(event)
        if actor is None:
            return await handler(event, data)
        if (await self.restrictions.read(actor.id)).blocked:
            return await self.notify(event, actor.id)
        try:
            with incoming.set((self.restrictions, actor.id)):
                return await handler(event, data)
        except CustomerBlocked:
            # A restriction committed during an external read. The new
            # intent has rolled back before we notify the customer.
            return await self.notify(event, actor.id)

    async def notify(self, event: TelegramObject, actor_id: int) -> None:
        if isinstance(event, CallbackQuery):
            await self.bot.answer_callback_query(
                event.id, await self.copy.text("restriction.callback"), show_alert=True
            )
        elif isinstance(event, Message):
            await send_text(self.bot, actor_id, await self.copy.content.get("restriction.notice"))
