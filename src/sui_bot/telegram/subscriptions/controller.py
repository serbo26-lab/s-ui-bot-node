"""Current actor authorization and durable target navigation guard every refresh."""

from collections.abc import Callable
from datetime import UTC, datetime

from aiogram.types import CallbackQuery, Message

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import ActionHandler
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.subscriptions.params import SUBSCRIPTIONS, SubscriptionParams
from sui_bot.telegram.subscriptions.views import SubscriptionViews


class SubscriptionController:
    def __init__(
        self,
        views: SubscriptionViews,
        publisher: ScreenPublisher,
        locks: ActorLocks,
        allowed: Callable[[int], bool],
    ) -> None:
        self.views, self.publisher, self.locks, self.allowed = views, publisher, locks, allowed
        self.guides: ActionHandler | None = None
        self.commerce: ActionHandler | None = None
        self.note: ActionHandler | None = None

    async def show(
        self, actor_id: int, params: SubscriptionParams, message_id: int | None = None
    ) -> None:
        if not self.allowed(actor_id):
            raise NavigationUnavailable()
        await self.publisher.show(
            actor_id,
            await self.views.build(actor_id, params),
            now=datetime.now(UTC),
            message_id=message_id,
        )

    async def open_message(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is not None and self.allowed(actor.id):
            async with self.locks.hold(actor.id):
                await self.show(actor.id, SubscriptionParams())

    async def open_callback(self, query: CallbackQuery) -> None:
        actor = private_actor(query)
        if actor is not None and self.allowed(actor.id) and isinstance(query.message, Message):
            async with self.locks.hold(actor.id):
                await self.show(actor.id, SubscriptionParams(), query.message.message_id)
        await query.answer()

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        if (
            view.requires_admin
            or view.state.route != SUBSCRIPTIONS
            or not self.allowed(view.actor_id)
        ):
            raise NavigationUnavailable()
        if action.name == "note" and self.note:
            return await self.note(action, data, message_id)
        if action.name.startswith("guide_") and self.guides:
            return await self.guides(action, data, message_id)
        if action.name in {"renew", "change", "buy"} and self.commerce is not None:
            return await self.commerce(action, data, message_id)
        if action.name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=False
            )
        elif action.name in {
            "connect",
            "overview",
            "earlier",
            "later",
            "previous",
            "next",
            "refresh",
            "text_previous",
            "text_next",
            "happ",
            "clash",
        }:
            params = SubscriptionParams.model_validate({**view.state.params, **action.params})
            await self.show(view.actor_id, params, message_id)
        else:
            raise NavigationUnavailable()
        return None
