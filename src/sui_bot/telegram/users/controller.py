"""Directory rows enter the one shared profile and retain exact list context."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.form_navigation import administrative_origin
from sui_bot.telegram.profiles.controller import ProfileController
from sui_bot.telegram.profiles.views import ProfileParams
from sui_bot.telegram.users.params import DIRECTORY, DirectoryParams
from sui_bot.telegram.users.views import UserViews


class UserController(AdminScreens):
    def __init__(
        self,
        views: UserViews,
        profiles: ProfileController,
        begin_search: Callable[[ResolvedAction], Awaitable[None]],
    ) -> None:
        super().__init__(profiles.publisher, profiles.administrator)
        self.views, self.profiles, self.begin_search = views, profiles, begin_search

    async def directory(self, origin: View, params: DirectoryParams, message_id: int) -> None:
        self.require(origin)
        await self.show(
            origin.actor_id,
            await self.views.build(params, back=origin.parent_token is not None),
            parent=origin.parent_token,
            message_id=message_id,
        )

    async def from_admin(self, action: ResolvedAction, _data: str, message_id: int) -> None:
        self.require(action.view)
        if action.view.state.route != HOME or action.name != "users":
            raise NavigationUnavailable()
        await self.show(
            action.view.actor_id,
            await self.views.build(DirectoryParams(), back=True),
            parent=action.view.token,
            message_id=message_id,
        )

    async def restore(self, origin: View, message_id: int) -> None:
        if origin.state.route != DIRECTORY:
            raise NavigationUnavailable()
        await self.directory(
            origin, DirectoryParams.model_validate(origin.state.params), message_id
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        if action.view.state.route != DIRECTORY:
            raise NavigationUnavailable()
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
            if origin.state.route != HOME:
                raise NavigationUnavailable()
            await self.show(
                origin.actor_id,
                await home_screen(self.views.copy.content),
                parent=origin.parent_token,
                message_id=message_id,
            )
        elif action.name == "search":
            await self.begin_search(action)
        elif action.name.startswith("user_"):
            await self._profile(action, message_id)
        else:
            await self._browse(action, message_id)
        return None

    async def _profile(self, action: ResolvedAction, message_id: int) -> None:
        params = ProfileParams.model_validate(action.params)
        if await self.views.directory.users.get(params.telegram_id) is None:
            raise NavigationUnavailable()
        await self.profiles.show(
            action.view.actor_id, params, parent=action.view.token, message_id=message_id
        )

    async def _browse(self, action: ResolvedAction, message_id: int) -> None:
        params = DirectoryParams.model_validate(action.view.state.params)
        values = params.model_dump(mode="json")
        if action.name == "previous" and params.previous is not None:
            origin, _ = await administrative_origin(
                self.publisher, action.view.actor_id, params.previous, self.administrator
            )
            before = DirectoryParams.model_validate(origin.state.params)
            if origin.state.route != DIRECTORY or (before.mode, before.query) != (
                params.mode,
                params.query,
            ):
                raise NavigationUnavailable()
            params = before
        elif action.name == "next":
            params = DirectoryParams.model_validate(
                {**values, **action.params, "previous": action.view.token, "page": params.page + 1}
            )
        elif action.name in {"mode_active", "mode_all", "first", "clear_search"}:
            params = DirectoryParams.model_validate(
                {
                    **values,
                    **action.params,
                    "after": None,
                    "previous": None,
                    "page": 1,
                    "query": None if action.name == "clear_search" else params.query,
                }
            )
        elif action.name != "refresh":
            raise NavigationUnavailable()
        await self.directory(action.view, params, message_id)
