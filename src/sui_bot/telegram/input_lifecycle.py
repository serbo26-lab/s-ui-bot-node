"""Commands and SQL-defined main menus end the previous text input context."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject, Update

from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.models import InputUnavailable
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.locks import ActorLocks


class InputExitMiddleware(BaseMiddleware):
    def __init__(
        self,
        content: ContentRepository,
        menu_keys: tuple[str, ...],
        locks: ActorLocks,
        cancel: Callable[[int, int], Awaitable[None]],
        allowed: Callable[[int], bool],
    ) -> None:
        self.content, self.menu_keys, self.locks = content, menu_keys, locks
        self.cancel, self.allowed = cancel, allowed

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        actor = private_actor(event)
        if (
            isinstance(event, Message)
            and actor is not None
            and self.allowed(actor.id)
            and event.text
        ):
            labels = [value.text for value in await self.content.get_many(self.menu_keys)]
            if event.text.startswith("/") or event.text in labels:
                update = data.get("event_update")
                if not isinstance(update, Update):
                    return None
                async with self.locks.hold(actor.id):
                    try:
                        await self.cancel(actor.id, update.update_id)
                    except InputUnavailable:
                        return None
        return await handler(event, data)
