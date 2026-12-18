"""Confirmed manual passes and read-only histories share the existing administration source."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View, ViewState
from sui_bot.reminders.history import HistoryKind
from sui_bot.reminders.outgoing import NoticeUnavailable
from sui_bot.telegram import controls
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.reminders.history_views import (
    HISTORY,
    STATISTICS,
    HistoryParams,
    ReminderHistoryViews,
)
from sui_bot.telegram.reminders.params import HOME
from sui_bot.telegram.reminders.sending import ReminderDeliveries
from sui_bot.telegram.screens import Screen, ScreenButton, ScreenPublisher

SEND = "admin.reminders.send"
UNAVAILABLE = "reminders.send.unavailable"


class ReminderDeliveryController(AdminScreens):
    def __init__(
        self,
        views: ReminderHistoryViews,
        sender: ReminderDeliveries | None,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        restore_origin: Callable[[View, int], Awaitable[None]],
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.sender, self.restore_origin = views, sender, restore_origin

    async def open(self, action: ResolvedAction, message: int) -> str | None:
        self.require(action.view)
        if action.view.state.route != HOME:
            raise NavigationUnavailable()
        if action.name == "send_check":
            if self.sender is None:
                return await self.views.copy.text(UNAVAILABLE)
            frame = await self.confirmation()
        elif action.name == "statistics":
            frame = await self.views.statistics()
        elif action.name in {"history_sent", "history_errors", "history_runs", "history_archive"}:
            frame = await self.views.frame(HistoryParams(kind=HistoryKind(action.name[8:])))
        else:
            raise NavigationUnavailable()
        await self.show(action.view.actor_id, frame, parent=action.view.token, message_id=message)
        return None

    async def confirmation(self) -> Screen:
        rows: list[tuple[ScreenButton, ...]] = [
            (await controls.button(self.views.copy, "reminders.send.confirm", "send"),)
        ]
        await controls.tail(self.views.copy, rows, back=True, back_key="texts.cancel")
        return Screen(
            await self.views.copy.content.get("reminders.send.title"),
            await self.views.copy.content.get("reminders.send.body"),
            ViewState(route=SEND, actions={"send": {}}),
            tuple(rows),
        )

    async def restore(self, origin: View, message: int) -> None:
        self.require(origin)
        if origin.state.route == HISTORY:
            frame = await self.views.frame(HistoryParams.model_validate(origin.state.params))
        elif origin.state.route == STATISTICS:
            frame = await self.views.statistics()
        elif origin.state.route == SEND:
            frame = await self.confirmation()
        else:
            await self.restore_origin(origin, message)
            return
        await self.show(origin.actor_id, frame, parent=origin.parent_token, message_id=message)

    async def act(self, action: ResolvedAction, data: str, message: int) -> str | None:
        self.require(action.view)
        now = datetime.now(UTC)
        if action.name == "close":
            await self.publisher.close(
                data, action.view.actor_id, message, now=now, administrator=True
            )
        elif action.name == "back":
            parent = await self.publisher.navigation.parent(
                data,
                action.view.actor_id,
                action.view.actor_id,
                message,
                now=now,
                administrator=True,
            )
            await self.restore(parent, message)
        elif action.view.state.route == SEND and action.name == "send":
            if self.sender is None:
                return await self.views.copy.text(UNAVAILABLE)
            try:
                await self.sender.runs.manual(action.view, now=now)
            except NoticeUnavailable:
                return await self.views.copy.text(UNAVAILABLE)
            await self.show(
                action.view.actor_id,
                await self.views.frame(HistoryParams(kind=HistoryKind.RUNS)),
                parent=action.view.parent_token,
                message_id=message,
            )
            return await self.views.copy.text("reminders.send.queued")
        elif action.view.state.route == HISTORY and action.name in {
            "refresh",
            "previous",
            "next",
            "text_previous",
            "text_next",
        }:
            params = HistoryParams.model_validate({**action.view.state.params, **action.params})
            await self.show(
                action.view.actor_id,
                await self.views.frame(params),
                parent=action.view.parent_token,
                message_id=message,
            )
        elif action.view.state.route == STATISTICS and action.name == "refresh":
            await self.restore(action.view, message)
        else:
            raise NavigationUnavailable()
        return None
