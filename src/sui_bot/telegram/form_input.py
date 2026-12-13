"""Administrative text forms share actor checks, update ordering and prompt delivery."""

from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from aiogram.types import Message, Update

from sui_bot.content.models import RichText
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.content import send_text
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.incoming import message_text
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher


class Captured[F](Protocol):
    @property
    def form(self) -> F | None: ...

    @property
    def invalid(self) -> bool: ...


@dataclass(frozen=True)
class InputCopy:
    invalid: str
    review: str
    unavailable: str


@dataclass(frozen=True)
class TextFormRuntime:
    publisher: ScreenPublisher
    copy: SqlCopy
    inputs: InputCoordinator
    locks: ActorLocks
    administrator: Callable[[int], bool]


class TextFormInput[F]:
    def __init__(
        self,
        runtime: TextFormRuntime,
        accept: Callable[[InputContext, RichText | None, int, datetime], Awaitable[Captured[F]]],
        show: Callable[[F], Awaitable[None]],
        keys: InputCopy,
        errors: tuple[type[Exception], ...],
    ) -> None:
        self.runtime, self.accept, self.show = runtime, accept, show
        self.keys = keys
        self.errors: tuple[type[Exception], ...] = (
            InputUnavailable,
            NavigationUnavailable,
            *errors,
        )

    async def capture(self, message: Message, context: InputContext, update: Update) -> None:
        actor = private_actor(message)
        if (
            actor is None
            or actor.id != context.actor_id
            or not self.runtime.administrator(actor.id)
        ):
            return
        async with self.runtime.locks.hold(actor.id):
            try:
                await self._capture(message, context, update)
            except self.errors:
                await self._notice(actor.id, self.keys.unavailable)

    async def _notice(self, actor_id: int, key: str) -> None:
        await send_text(
            self.runtime.publisher.bot, actor_id, await self.runtime.copy.content.get(key)
        )

    async def _capture(self, message: Message, context: InputContext, update: Update) -> None:
        now = datetime.now(UTC)
        if not context.awaiting:
            with suppress(InputUnavailable):
                await self.runtime.inputs.record_update(context.actor_id, update.update_id, now=now)
            await self._notice(context.actor_id, self.keys.review)
            return
        try:
            value = message_text(message)
        except ValueError:
            value = None
        accepted = await self.accept(context, value, update.update_id, now)
        if accepted.invalid or accepted.form is None:
            await self._notice(context.actor_id, self.keys.invalid)
        else:
            await self.show(accepted.form)
