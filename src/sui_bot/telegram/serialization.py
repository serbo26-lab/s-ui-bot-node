"""Serialize complete actor intake before asynchronous filters can observe state."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from sui_bot.storage.database import Database
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.locks import ActorLocks


class ActorIntake(BaseMiddleware):
    def __init__(
        self, locks: ActorLocks, allowed: Callable[[int], bool], database: Database
    ) -> None:
        self.locks, self.allowed = locks, allowed
        self.database = database

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        actor = private_actor(event)
        if actor is None or not self.allowed(actor.id):
            return await handler(event, data)
        async with self.locks.hold(actor.id), self.database.action():
            return await handler(event, data)
