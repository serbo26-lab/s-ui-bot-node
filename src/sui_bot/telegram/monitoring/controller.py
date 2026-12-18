"""Period changes refresh the same administrative card and keep its home parent."""

from collections.abc import Callable
from datetime import UTC, datetime

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.monitoring.views import ROUTE, MonitoringViews, MonitorParams
from sui_bot.telegram.screens import ScreenPublisher


class MonitoringController(AdminScreens):
    def __init__(
        self,
        views: MonitoringViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
    ) -> None:
        super().__init__(publisher, administrator)
        self.views = views

    async def from_admin(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        self.require(action.view)
        if action.view.state.route != HOME or action.name != "monitoring":
            raise NavigationUnavailable()
        await self.show(
            action.view.actor_id,
            await self.views.build(MonitorParams()),
            parent=action.view.token,
            message_id=message_id,
        )
        return None

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        self.require(view)
        if view.state.route != ROUTE:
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
            if origin.state.route != HOME:
                raise NavigationUnavailable()
            await self.show(
                view.actor_id,
                await home_screen(self.views.copy.content),
                parent=origin.parent_token,
                message_id=message_id,
            )
        elif action.name in {"refresh", "today", "week", "month", "all", "toggle"}:
            params = MonitorParams.model_validate({**view.state.params, **action.params})
            await self.show(
                view.actor_id,
                await self.views.build(params),
                parent=view.parent_token,
                message_id=message_id,
            )
        else:
            raise NavigationUnavailable()
        return None
