"""Observe real Telegram actors before a handler reads the customer registry."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from sui_bot.telegram.actors import private_actor
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository


def utc_now() -> datetime:
    return datetime.now(UTC)


class CustomerMiddleware(BaseMiddleware):
    def __init__(
        self,
        customers: CustomerRepository,
        allowed: Callable[[int], bool],
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.customers, self.allowed, self.clock = customers, allowed, clock

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        actor = private_actor(event)
        if actor is not None and self.allowed(actor.id):
            data["customer"] = await self.customers.observe(
                TelegramIdentity(
                    telegram_id=actor.id,
                    username=actor.username,
                    first_name=actor.first_name,
                    last_name=actor.last_name,
                    language_code=actor.language_code,
                ),
                at=self.clock(),
            )
        return await handler(event, data)
