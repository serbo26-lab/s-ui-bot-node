"""Authorize profile transitions and restore the exact stored source context."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.navigation import ActionHandler
from sui_bot.telegram.profiles.views import PROFILE, ProfileParams, ProfileViews
from sui_bot.telegram.screens import ScreenPublisher

Restore = Callable[[View, int, str], Awaitable[None]]
OpenTickets = Callable[[int, int, str, int], Awaitable[None]]


class ProfileController:
    def __init__(
        self,
        views: ProfileViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        restore: Restore,
        open_tickets: OpenTickets,
        begin_restriction: Callable[[ResolvedAction], Awaitable[None]] | None = None,
    ) -> None:
        self.views, self.publisher, self.administrator = views, publisher, administrator
        self.restore_source, self.open_tickets = restore, open_tickets
        self.begin_restriction = begin_restriction
        self.direct: ActionHandler | None = None
        self.open_payments: OpenTickets | None = None

    def require(self, actor_id: int) -> None:
        if not self.administrator(actor_id):
            raise NavigationUnavailable()

    async def show(
        self, actor_id: int, params: ProfileParams, *, parent: str | None, message_id: int
    ) -> View:
        self.require(actor_id)
        return await self.publisher.show(
            actor_id,
            await self.views.build(params, back=parent is not None),
            now=datetime.now(UTC),
            parent_token=parent,
            message_id=message_id,
            requires_admin=True,
            administrator=True,
        )

    async def restore(self, origin: View, message_id: int) -> None:
        if origin.state.route != PROFILE or not origin.requires_admin:
            raise NavigationUnavailable()
        await self.show(
            origin.actor_id,
            ProfileParams.model_validate(origin.state.params),
            parent=origin.parent_token,
            message_id=message_id,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view.actor_id)
        if not action.view.requires_admin or action.view.state.route != PROFILE:
            raise NavigationUnavailable()
        params = ProfileParams.model_validate(action.view.state.params)
        if action.name == "close":
            await self.publisher.close(
                data, action.view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
        elif action.name == "back":
            origin = await self.publisher.navigation.parent(
                data,
                action.view.actor_id,
                action.view.actor_id,
                message_id,
                now=datetime.now(UTC),
                administrator=True,
            )
            await self.restore_source(origin, message_id, action.view.token)
        elif action.name == "payments" and self.open_payments:
            await self.open_payments(
                action.view.actor_id, params.telegram_id, action.view.token, message_id
            )
        elif action.name == "tickets":
            await self.open_tickets(
                action.view.actor_id, params.telegram_id, action.view.token, message_id
            )
        elif action.name == "restriction" and self.begin_restriction is not None:
            await self.begin_restriction(action)
        elif action.name == "direct_message" and self.direct:
            return await self.direct(action, data, message_id)
        elif action.name in {"next", "previous", "text_previous", "text_next"}:
            state = {**action.view.state.params, "text_page": 0, **action.params}
            await self.show(
                action.view.actor_id,
                ProfileParams.model_validate(state),
                parent=action.view.parent_token,
                message_id=message_id,
            )
        elif action.name == "refresh":
            await self.show(
                action.view.actor_id, params, parent=action.view.parent_token, message_id=message_id
            )
        else:
            raise NavigationUnavailable()
        return None
