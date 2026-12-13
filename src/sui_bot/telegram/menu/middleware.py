"""A completed private interaction can refresh an existing keyboard without repeated prompts."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.menu.receipts.models import Reason
from sui_bot.telegram.menu.refresh import MenuRefresh


class MenuRefreshMiddleware(BaseMiddleware):
    def __init__(self, refresh: MenuRefresh) -> None:
        self.refresh = refresh

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        result = await handler(event, data)
        actor, update = private_actor(event), data.get("event_update")
        if actor is not None and isinstance(update, Update):
            await self.refresh.automatic(actor.id, reason=Reason.EVENT, update_id=update.update_id)
        return result
