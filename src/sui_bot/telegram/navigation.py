"""Resolve callbacks once and dispatch under the shared actor lock."""

from collections.abc import Awaitable, Callable, Set
from dataclasses import dataclass
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.types import CallbackQuery, Message, Update
from pydantic import ValidationError

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.models import InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.content import send_text
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher

ActionHandler = Callable[[ResolvedAction, str, int], Awaitable[str | None]]


@dataclass(frozen=True)
class Destination:
    handler: ActionHandler
    requires_admin: bool = False
    preserves_input: bool = False
    input_actions: frozenset[str] = frozenset()
    acknowledge_early: frozenset[str] = frozenset()

    def ends_input(self, action: str) -> bool:
        return not self.preserves_input and action != "close" and action not in self.input_actions


class NavigationController:
    def __init__(
        self,
        publisher: ScreenPublisher,
        content: ContentRepository,
        locks: ActorLocks,
        allowed: Callable[[int], bool],
        administrator: Callable[[int], bool],
        *,
        before_action: Callable[[ResolvedAction], Awaitable[None]] | None = None,
    ) -> None:
        self.publisher, self.content, self.locks = publisher, content, locks
        self.allowed, self.administrator = allowed, administrator
        self.before_action = before_action
        self.destinations: dict[str, Destination] = {}

    def register(
        self,
        route: str,
        handler: ActionHandler,
        *,
        requires_admin: bool = False,
        preserves_input: bool = False,
        input_actions: Set[str] = frozenset(),
        acknowledge_early: Set[str] = frozenset(),
    ) -> None:
        if not route or route in self.destinations:
            raise ValueError("Navigation routes must be nonempty and registered once")
        self.destinations[route] = Destination(
            handler,
            requires_admin,
            preserves_input,
            frozenset(input_actions),
            frozenset(acknowledge_early),
        )

    async def callback(self, query: CallbackQuery, event_update: Update | None = None) -> None:
        actor, message = private_actor(query), query.message
        if actor is None or not self.allowed(actor.id) or not isinstance(message, Message):
            await query.answer()
            return
        actor_id = actor.id
        async with self.locks.hold(actor_id):
            acknowledged = False
            try:
                administrator = self.administrator(actor_id)
                action = await self.publisher.navigation.resolve(
                    query.data or "",
                    actor_id,
                    actor_id,
                    message.message_id,
                    now=datetime.now(UTC),
                    administrator=administrator,
                )
                destination = self.destinations.get(action.view.state.route)
                if destination is None or (destination.requires_admin and not administrator):
                    raise NavigationUnavailable()
                action = ResolvedAction(
                    action.view,
                    action.name,
                    action.params,
                    event_update.update_id if event_update is not None else None,
                )
                if self.before_action is not None and destination.ends_input(action.name):
                    await self.before_action(action)
                if action.name in destination.acknowledge_early:
                    await query.answer()
                    acknowledged = True
                alert = await destination.handler(action, query.data or "", message.message_id)
            except NavigationUnavailable, InputUnavailable, ValidationError:
                unavailable = await self.content.get("navigation.unavailable")
                alert = unavailable.text
            if not acknowledged:
                await query.answer(alert, show_alert=alert is not None)
            elif alert is not None:
                await send_text(self.publisher.bot, actor_id, RichText(alert))


def router(controller: NavigationController) -> Router:
    result = Router(name="durable_navigation")
    result.callback_query.register(controller.callback, F.data.startswith("nav:"))
    return result
