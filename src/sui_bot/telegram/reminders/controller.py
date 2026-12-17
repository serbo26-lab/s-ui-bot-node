"""Read-only reminder navigation never invokes delivery or modifies native access."""

from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.home import HOME as ADMIN
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.reminders.params import HOME, QUEUE, QueueParams
from sui_bot.telegram.reminders.views import ReminderViews
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.texts.params import DIRECTORY


class ReminderController(AdminScreens):
    def __init__(
        self,
        views: ReminderViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        restore_origin: Callable[[View, int], Awaitable[None]],
        entries: Mapping[str, Callable[[ResolvedAction, int], Awaitable[str | None]]],
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.restore_origin = views, restore_origin
        self.entries = dict(entries)

    async def from_texts(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        self.require(action.view)
        if action.view.state.route not in (DIRECTORY, ADMIN) or action.name != "reminders":
            raise NavigationUnavailable()
        await self.show(
            action.view.actor_id,
            await self.views.frame(None, back=True),
            parent=action.view.token,
            message_id=message_id,
        )
        return None

    async def restore(self, origin: View, message_id: int) -> None:
        self.require(origin)
        if origin.state.route not in {HOME, QUEUE}:
            await self.restore_origin(origin, message_id)
            return
        params = (
            QueueParams.model_validate(origin.state.params) if origin.state.route == QUEUE else None
        )
        await self.show(
            origin.actor_id,
            await self.views.frame(params, back=origin.parent_token is not None),
            parent=origin.parent_token,
            message_id=message_id,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        self.require(view)
        if view.state.route not in {HOME, QUEUE}:
            raise NavigationUnavailable()
        if action.name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
        elif action.name == "back":
            origin = await self.publisher.navigation.parent(
                data,
                view.actor_id,
                view.actor_id,
                message_id,
                now=datetime.now(UTC),
                administrator=True,
            )
            await self.restore(origin, message_id)
        elif view.state.route == HOME and action.name in self.entries:
            return await self.entries[action.name](action, message_id)
        elif view.state.route == HOME and action.name in {"queue_paid", "queue_trial"}:
            params = QueueParams.model_validate(action.params)
            await self.show(
                view.actor_id,
                await self.views.frame(params, back=True),
                parent=view.token,
                message_id=message_id,
            )
        elif view.state.route == QUEUE and action.name in {
            "refresh",
            "previous",
            "next",
            "text_previous",
            "text_next",
        }:
            params = QueueParams.model_validate({**view.state.params, **action.params})
            await self.show(
                view.actor_id,
                await self.views.frame(params, back=True),
                parent=view.parent_token,
                message_id=message_id,
            )
        elif action.name == "refresh":
            await self.restore(view, message_id)
        else:
            raise NavigationUnavailable()
        return None
