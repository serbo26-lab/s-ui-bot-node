"""Route input by a durable snapshot; handlers recheck it before committing."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from aiogram import Router
from aiogram.filters import BaseFilter
from aiogram.types import Message, Update

from sui_bot.interaction.models import InputContext
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.actors import private_actor

InputHandler = Callable[[Message, InputContext, Update], Awaitable[None]]


class CurrentInput(BaseFilter):
    def __init__(
        self, coordinator: InputCoordinator, feature: str, allowed: Callable[[int], bool]
    ) -> None:
        self.coordinator, self.feature, self.allowed = coordinator, feature, allowed

    async def __call__(self, message: Message) -> bool | dict[str, InputContext]:
        actor = private_actor(message)
        if actor is None or not self.allowed(actor.id):
            return False
        current = await self.coordinator.current(actor.id, now=datetime.now(UTC))
        if current is None or current.feature != self.feature:
            return False
        return {"input_context": current}


def router(
    coordinator: InputCoordinator,
    allowed: Callable[[int], bool],
    handlers: dict[str, InputHandler],
) -> Router:
    result = Router(name="durable_input")
    for feature, handler in handlers.items():
        result.message.register(handler, CurrentInput(coordinator, feature, allowed))
    return result
