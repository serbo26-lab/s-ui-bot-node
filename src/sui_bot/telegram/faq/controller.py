"""Serialize navigation against current FAQ data and recheck actor access on every entry."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from aiogram.types import CallbackQuery, Message
from pydantic import ValidationError

from sui_bot.faq.models import FaqUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.faq.views import FAQ_VIEW, BrowseParams, FaqViews
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher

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
        actor = message.from_user
        if actor is None or message.chat.type != "private" or message.chat.id != actor.id:
            return
        if self.allowed(actor.id):
            await self.open(actor.id)

    async def open(self, actor_id: int, *, entry_id: int = 0, origin: View | None = None) -> None:
        if not self.allowed(actor_id):
            raise NavigationUnavailable()
        async with self.locks.hold(actor_id):
            token = origin.token if origin is not None else None
            await self._show(actor_id, BrowseParams(entry_id=entry_id, home_parent=token), token)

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

    async def callback(self, query: CallbackQuery) -> None:
        actor_id = query.from_user.id
        message = query.message
        if (
            not self.allowed(actor_id)
            or not isinstance(message, Message)
            or message.chat.type != "private"
            or message.chat.id != actor_id
        ):
            await query.answer()
            return
        async with self.locks.hold(actor_id):
            try:
                action = await self.publisher.navigation.resolve(
                    query.data or "", actor_id, actor_id, message.message_id, now=datetime.now(UTC)
                )
                if action.view.state.route != FAQ_VIEW:
                    raise NavigationUnavailable()
                await self._act(action, query.data or "", message.message_id)
            except NavigationUnavailable, FaqUnavailable, ValidationError:
                await query.answer(await self.views.label("faq.unavailable"), show_alert=True)
                return
            await query.answer()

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
