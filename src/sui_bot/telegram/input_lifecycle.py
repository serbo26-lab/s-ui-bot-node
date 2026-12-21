"""Commands and SQL-defined main menus end the previous text input context."""

from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any

from aiogram import BaseMiddleware
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.exceptions import TelegramAPIError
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

    async def exit_input(self, actor_id: int, update: object) -> bool:
        if not isinstance(update, Update):
            return False
        async with self.locks.hold(actor_id):
            try:
                await self.cancel(actor_id, update.update_id)
            except InputUnavailable:
                return False
        return True

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        actor = private_actor(event)
        if (
            not isinstance(event, Message)
            or not event.text
            or actor is None
            or not self.allowed(actor.id)
        ):
            return await handler(event, data)

        labels = await self.content.get_many(self.menu_keys)
        selected = any(event.text == label.text for label in labels)
        if (selected or event.text.startswith("/")) and not await self.exit_input(
            actor.id, data.get("event_update")
        ):
            return None

        result = await handler(event, data)
        if selected and result is not UNHANDLED and event.forward_origin is None:
            # Only the incoming reply-keyboard echo, never the published card or a callback.
            with suppress(TelegramAPIError, TimeoutError):
                await data["bot"](event.delete(), request_timeout=3)
        return result
