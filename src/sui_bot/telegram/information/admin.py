"""Visibility changes require a current, owner-bound preview with explicit target flags."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.information.models import InformationConflict
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.form_navigation import administrative_origin
from sui_bot.telegram.information.params import ADMIN, CONFIRM, SettingsParams
from sui_bot.telegram.information.views import InformationViews
from sui_bot.telegram.screens import ScreenPublisher


class InformationAdmin(AdminScreens):
    def __init__(
        self,
        views: InformationViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        open_text: Callable[[View, str, int], Awaitable[None]],
        open_links: Callable[[View, int], Awaitable[None]],
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.open_text = views, open_text
        self.open_links = open_links

    async def from_admin(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        self.require(action.view)
        await self.show(
            action.view.actor_id,
            await self.views.settings(back=True),
            parent=action.view.token,
            message_id=message_id,
        )
        return None

    async def restore(self, origin: View, message_id: int) -> None:
        self.require(origin)
        if origin.state.route == HOME:
            frame = await home_screen(
                self.views.copy.content, interface=bool(origin.state.params.get("interface"))
            )
        elif origin.state.route == ADMIN:
            frame = await self.views.settings(back=origin.parent_token is not None)
        else:
            raise NavigationUnavailable()
        await self.show(origin.actor_id, frame, parent=origin.parent_token, message_id=message_id)

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        try:
            await self._act(action, data, message_id)
        except InformationConflict:
            return await self.views.copy.text("information.conflict")
        return None

    async def _act(self, action: ResolvedAction, data: str, message_id: int) -> None:
        view = action.view
        if action.name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
            return
        if action.name == "back":
            origin = await self.publisher.navigation.parent(
                data,
                view.actor_id,
                view.actor_id,
                message_id,
                now=datetime.now(UTC),
                administrator=True,
            )
            await self.restore(origin, message_id)
            return
        if view.state.route == ADMIN:
            await self._settings(action, message_id)
        elif view.state.route == CONFIRM and action.name == "confirm":
            params = SettingsParams.model_validate(view.state.params)
            if view.parent_token is None:
                raise NavigationUnavailable()
            origin, _ = await administrative_origin(
                self.publisher, view.actor_id, view.parent_token, self.administrator
            )
            if origin.state.route != ADMIN:
                raise NavigationUnavailable()
            await self.views.repository.configure(
                params.visibility, expected_revision=params.revision
            )
            await self.restore(origin, message_id)
        else:
            raise NavigationUnavailable()

    async def _settings(self, action: ResolvedAction, message_id: int) -> None:
        view = action.view
        parent: str | None
        params = SettingsParams.model_validate(view.state.params)
        if action.name == "links":
            await self.open_links(view, message_id)
            return
        if action.name in {"privacy", "agreement"}:
            await self.open_text(view, "information." + action.name + ".url", message_id)
            return
        if action.name in {"body", "feedback_body"}:
            key = "information.body" if action.name == "body" else "information.feedback.body"
            await self.open_text(view, key, message_id)
            return
        if action.name in {"menu", "feedback"}:
            current = await self.views.repository.get()
            if current.revision != params.revision:
                raise InformationConflict()
            field = "enabled" if action.name == "menu" else "feedback_enabled"
            proposal = params.visibility.model_copy(
                update={field: not getattr(params.visibility, field)}
            )
            frame = await self.views.confirmation(
                params.model_copy(update={"visibility": proposal})
            )
            parent = view.token
        elif action.name == "refresh":
            frame = await self.views.settings(back=view.parent_token is not None)
            parent = view.parent_token
        else:
            raise NavigationUnavailable()
        await self.show(view.actor_id, frame, parent=parent, message_id=message_id)
