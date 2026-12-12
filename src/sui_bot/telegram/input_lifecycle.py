"""Commands and SQL-defined main menus end the previous text input context."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject

from sui_bot.content.repository import ContentRepository
from sui_bot.telegram.locks import ActorLocks


class InputExitMiddleware(BaseMiddleware):
    def __init__(
        self,
        content: ContentRepository,
        menu_keys: tuple[str, ...],
        locks: ActorLocks,
        cancel: Callable[[int], Awaitable[None]],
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
        if (
            isinstance(event, Message)
            and event.from_user is not None
            and event.chat.type == "private"
            and event.chat.id == event.from_user.id
            and self.allowed(event.from_user.id)
            and event.text is not None
        ):
            labels = [(await self.content.get(key)).text for key in self.menu_keys]
            if event.text.startswith("/") or event.text in labels:
                async with self.locks.hold(event.from_user.id):
                    await self.cancel(event.from_user.id)
        return await handler(event, data)
