"""One administrative publisher and return renderer for FAQ workflows."""

from collections.abc import Callable
from datetime import UTC, datetime

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.home import HOME
from sui_bot.telegram.faq.editing.params import MANAGE, SETTINGS, ManageParams
from sui_bot.telegram.faq.editing.tree_views import TreeViews
from sui_bot.telegram.faq.editing.views import ManagementViews
from sui_bot.telegram.screens import Screen, ScreenPublisher


class AdminFaqScreens:
    def __init__(
        self,
        views: ManagementViews,
        tree: TreeViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
    ) -> None:
        self.views, self.tree, self.publisher, self.administrator = (
            views,
            tree,
            publisher,
            administrator,
        )

    async def show(
        self,
        actor_id: int,
        screen: Screen,
        *,
        parent: str | None = None,
        message_id: int | None = None,
    ) -> None:
        await self.publisher.show(
            actor_id,
            screen,
            now=datetime.now(UTC),
            parent_token=parent,
            message_id=message_id,
            requires_admin=True,
            administrator=self.administrator(actor_id),
        )

    async def origin(self, token: str, actor_id: int) -> View:
        return await self.publisher.navigation.origin(
            token,
            actor_id,
            actor_id,
            now=datetime.now(UTC),
            administrator=self.administrator(actor_id),
        )

    async def navigate(self, action: ResolvedAction, data: str, message_id: int) -> bool:
        actor_id, now = action.view.actor_id, datetime.now(UTC)
        if action.name == "close":
            await self.publisher.close(
                data, actor_id, message_id, now=now, administrator=self.administrator(actor_id)
            )
        elif action.name == "back":
            origin = await self.publisher.navigation.parent(
                data,
                actor_id,
                actor_id,
                message_id,
                now=now,
                administrator=self.administrator(actor_id),
            )
            await self.restore(origin, message_id)
        else:
            return False
        return True

    async def restore(self, origin: View, message_id: int) -> None:
        if origin.state.route == HOME:
            screen = await self.views.home(interface=bool(origin.state.params.get("interface")))
        elif origin.state.route == MANAGE:
            params = ManageParams.model_validate(origin.state.params)
            screen = await self.views.build(params, back=origin.parent_token is not None)
        elif origin.state.route == SETTINGS:
            params = ManageParams.model_validate(origin.state.params)
            screen = await self.tree.settings(params.entry_id)
        else:
            raise NavigationUnavailable()
        await self.show(origin.actor_id, screen, parent=origin.parent_token, message_id=message_id)
