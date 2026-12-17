"""Serialize navigation against current FAQ data and recheck actor access on every entry."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from aiogram.types import Message

from sui_bot.faq.instructions import published
from sui_bot.faq.models import FaqUnavailable
from sui_bot.monitoring.events import Observations
from sui_bot.monitoring.models import Event
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.faq.views import FAQ_VIEW, BrowseParams, FaqViews
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher

UNAVAILABLE = "faq.unavailable"
RestoreOrigin = Callable[[View, int], Awaitable[None]]


class FaqController:
    def __init__(
        self,
        views: FaqViews,
        publisher: ScreenPublisher,
        locks: ActorLocks,
        allowed: Callable[[int], bool],
        *,
        restore_origin: RestoreOrigin | None = None,
    ) -> None:
        self.views, self.publisher, self.locks = views, publisher, locks
        self.allowed, self.restore_origin = allowed, restore_origin

    async def open_message(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is None:
            return
        if self.allowed(actor.id):
            await self.open(actor.id)

    async def open(self, actor_id: int, *, entry_id: int = 0, origin: View | None = None) -> None:
        if not self.allowed(actor_id):
            raise NavigationUnavailable()
        async with self.locks.hold(actor_id):
            token = origin.token if origin is not None else None
            await self._show(actor_id, BrowseParams(entry_id=entry_id, home_parent=token), token)

    async def guide(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        origin = action.view
        identifier = action.params.get("entry_id")
        if not self.allowed(origin.actor_id) or type(identifier) is not int:
            raise NavigationUnavailable()
        if identifier not in await published(self.views.faq.database):
            return await self.views.label(UNAVAILABLE)
        try:
            if action.source_update_id is not None:
                await Observations(self.views.faq.database).record(
                    Event.CONNECTION,
                    origin.actor_id,
                    action.source_update_id,
                    now=datetime.now(UTC),
                )
            params = BrowseParams(entry_id=identifier, home_parent=origin.token)
            await self._show(origin.actor_id, params, origin.token, message_id)
        except FaqUnavailable:
            return await self.views.label(UNAVAILABLE)
        return None

    async def _show(
        self,
        actor_id: int,
        params: BrowseParams,
        parent: str | None,
        message_id: int | None = None,
    ) -> None:
        screen = await self.views.build(params, back=parent is not None)
        await self.publisher.show(
            actor_id, screen, now=datetime.now(UTC), parent_token=parent, message_id=message_id
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        if not self.allowed(action.view.actor_id):
            raise NavigationUnavailable()
        try:
            await self._act(action, data, message_id)
        except FaqUnavailable:
            return await self.views.label(UNAVAILABLE)
        return None

    async def _act(self, action: ResolvedAction, data: str, message_id: int) -> None:
        view = action.view
        actor_id = view.actor_id
        params = BrowseParams.model_validate(view.state.params)
        if action.name == "close":
            await self.publisher.close(
                data, actor_id, message_id, now=datetime.now(UTC), administrator=False
            )
        elif action.name == "back":
            parent = await self.publisher.navigation.parent(
                data, actor_id, actor_id, message_id, now=datetime.now(UTC)
            )
            if parent.state.route == FAQ_VIEW:
                await self._show(
                    actor_id,
                    BrowseParams.model_validate(parent.state.params),
                    parent.parent_token,
                    message_id,
                )
            elif self.restore_origin is not None:
                await self.restore_origin(parent, message_id)
            else:
                raise NavigationUnavailable()
        elif action.name == "faq_root":
            await self._show(
                actor_id,
                BrowseParams(home_parent=params.home_parent),
                params.home_parent,
                message_id,
            )
        elif action.name.startswith("open_"):
            selected = BrowseParams.model_validate(
                {**action.params, "home_parent": params.home_parent}
            )
            await self._show(actor_id, selected, view.token, message_id)
        elif action.name in {"text_previous", "text_next", "children_previous", "children_next"}:
            selected = BrowseParams.model_validate({**params.model_dump(), **action.params})
            await self._show(actor_id, selected, view.parent_token, message_id)
        else:
            raise NavigationUnavailable()
