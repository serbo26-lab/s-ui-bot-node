"""Information callbacks recheck withdrawal and replace obsolete public controls."""

from collections.abc import Callable
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.types import Message

from sui_bot.information.models import InformationUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.information.params import FEEDBACK, PUBLIC, BrowseParams
from sui_bot.telegram.information.views import InformationViews
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher


class InformationController:
    def __init__(
        self,
        views: InformationViews,
        publisher: ScreenPublisher,
        locks: ActorLocks,
        allowed: Callable[[int], bool],
    ) -> None:
        self.views, self.publisher, self.locks, self.allowed = views, publisher, locks, allowed

    async def open_message(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is not None and self.allowed(actor.id):
            async with self.locks.hold(actor.id):
                await self.show(actor.id, BrowseParams(), feedback=False)

    async def show(
        self,
        actor_id: int,
        params: BrowseParams,
        *,
        feedback: bool,
        parent: str | None = None,
        message_id: int | None = None,
    ) -> None:
        try:
            frame = await self.views.build(params, feedback=feedback)
        except InformationUnavailable:
            frame = await self.views.unavailable()
            parent = None
        await self.publisher.show(
            actor_id, frame, now=datetime.now(UTC), parent_token=parent, message_id=message_id
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        if not self.allowed(view.actor_id) or view.state.route not in {PUBLIC, FEEDBACK}:
            raise NavigationUnavailable()
        if action.name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=False
            )
            return None
        params = BrowseParams.model_validate({**view.state.params, **action.params})
        if action.name == "back":
            parent = await self.publisher.navigation.parent(
                data, view.actor_id, view.actor_id, message_id, now=datetime.now(UTC)
            )
            if parent.state.route != PUBLIC:
                raise NavigationUnavailable()
            await self.show(
                view.actor_id,
                BrowseParams.model_validate(parent.state.params),
                feedback=False,
                parent=parent.parent_token,
                message_id=message_id,
            )
        elif action.name == "feedback" and view.state.route == PUBLIC:
            await self.show(
                view.actor_id,
                BrowseParams(),
                feedback=True,
                parent=view.token,
                message_id=message_id,
            )
        elif action.name in {
            "refresh",
            "text_previous",
            "text_next",
            "links_previous",
            "links_next",
        }:
            await self.show(
                view.actor_id,
                params,
                feedback=view.state.route == FEEDBACK,
                parent=view.parent_token,
                message_id=message_id,
            )
        else:
            raise NavigationUnavailable()
        return None


class InformationLabel(BaseFilter):
    def __init__(self, views: InformationViews) -> None:
        self.views = views

    async def __call__(self, message: Message) -> bool:
        return message.text is not None and message.text == await self.views.copy.text(
            "menu.information"
        )


def router(controller: InformationController) -> Router:
    result = Router(name="public_information")
    result.message.filter(F.chat.type == "private")
    result.message.register(controller.open_message, Command("information"))
    result.message.register(controller.open_message, InformationLabel(controller.views))
    return result
