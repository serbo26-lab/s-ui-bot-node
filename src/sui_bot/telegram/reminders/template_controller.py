"""Template navigation preserves the reminder type and exact bound message source."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.reminders.templates import notice_template
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.reminders.params import HOME
from sui_bot.telegram.reminders.template_views import (
    DIRECTORY,
    ReminderTemplateViews,
    TemplateParams,
)
from sui_bot.telegram.screens import ScreenPublisher


class ReminderTemplateController(AdminScreens):
    def __init__(
        self,
        views: ReminderTemplateViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        restore_origin: Callable[[View, int], Awaitable[None]],
        open_text: Callable[[View, str, int], Awaitable[None]],
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.restore_origin, self.open_text = views, restore_origin, open_text

    async def open(self, action: ResolvedAction, message_id: int) -> str | None:
        self.require(action.view)
        if action.view.state.route != HOME or action.name != "templates":
            raise NavigationUnavailable()
        await self.show(
            action.view.actor_id,
            await self.views.frame(TemplateParams(), back=True),
            parent=action.view.token,
            message_id=message_id,
        )
        return None

    async def restore(self, origin: View, message_id: int) -> None:
        self.require(origin)
        if origin.state.route != DIRECTORY:
            await self.restore_origin(origin, message_id)
            return
        await self.show(
            origin.actor_id,
            await self.views.frame(
                TemplateParams.model_validate(origin.state.params),
                back=origin.parent_token is not None,
            ),
            parent=origin.parent_token,
            message_id=message_id,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        if action.view.state.route != DIRECTORY:
            raise NavigationUnavailable()
        params = TemplateParams.model_validate(action.view.state.params)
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
            await self.restore(origin, message_id)
        elif params.kind is None and action.name.startswith("kind_"):
            selected = TemplateParams.model_validate(action.params)
            await self.show(
                action.view.actor_id,
                await self.views.frame(selected, back=True),
                parent=action.view.token,
                message_id=message_id,
            )
        elif params.kind is not None and action.name.startswith("template_"):
            return await self._slot(action, params, message_id)
        else:
            raise NavigationUnavailable()
        return None

    async def _slot(
        self, action: ResolvedAction, params: TemplateParams, message_id: int
    ) -> str | None:
        key = action.params.get("key")
        if not isinstance(key, str):
            raise NavigationUnavailable()
        try:
            selected = notice_template(key)
        except ValueError:
            raise NavigationUnavailable() from None
        if selected.kind != params.kind:
            raise NavigationUnavailable()
        try:
            await self.open_text(action.view, key, message_id)
        except KeyError:
            return await self.views.copy.text("texts.unavailable")
        return None
