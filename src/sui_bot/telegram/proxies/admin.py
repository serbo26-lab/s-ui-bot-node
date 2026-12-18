"""One administrative catalog preserves exact source pages and confirmed entry identities."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.form_navigation import administrative_origin
from sui_bot.telegram.proxies.params import DETAIL, DIRECTORY, DetailParams, PageParams
from sui_bot.telegram.proxies.views import ProxyViews
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram_proxies.edit_models import Form
from sui_bot.telegram_proxies.models import ProxyConflict, ProxyUnavailable

COMMANDS = frozenset({"add", "title", "url", "enabled", "remove", "up", "down", "global_enabled"})


class ProxyAdmin(AdminScreens):
    def __init__(
        self,
        views: ProxyViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        begin: Callable[[ResolvedAction], Awaitable[None]],
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.begin = views, begin

    async def from_admin(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        self.require(action.view)
        if action.view.state.route != HOME or action.name != "proxies":
            raise NavigationUnavailable()
        await self.show(
            action.view.actor_id,
            await self.views.directory(PageParams(), back=True),
            parent=action.view.token,
            message_id=message_id,
        )
        return None

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        try:
            await self._act(action, data, message_id)
        except ProxyConflict:
            return await self.views.copy.text("proxy.conflict")
        except ProxyUnavailable:
            return await self.views.copy.text("proxy.unavailable")
        return None

    async def _act(self, action: ResolvedAction, data: str, message_id: int) -> None:
        view = action.view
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
        elif action.name in COMMANDS or action.name.startswith(("mode_", "audience_")):
            await self.begin(action)
        elif action.name.startswith("entry_") and view.state.route == DIRECTORY:
            params = DetailParams.model_validate(
                {"identifier": action.params.get("identifier"), "revision": 1}
            )
            await self.show(
                view.actor_id,
                await self.views.detail(params.identifier, back=True),
                parent=view.token,
                message_id=message_id,
            )
        elif action.name in {"refresh", "previous", "next"}:
            await self.browse(action, message_id)
        else:
            raise NavigationUnavailable()

    async def browse(self, action: ResolvedAction, message_id: int) -> None:
        view = action.view
        if view.state.route == DIRECTORY:
            paging = PageParams.model_validate({**view.state.params, **action.params})
            await self.show(
                view.actor_id,
                await self.views.directory(paging, back=view.parent_token is not None),
                parent=view.parent_token,
                message_id=message_id,
            )
        elif view.state.route == DETAIL and action.name == "refresh":
            await self.restore(view, message_id)
        else:
            raise NavigationUnavailable()

    async def restore(self, origin: View, message_id: int) -> None:
        self.require(origin)
        if origin.state.route == DIRECTORY:
            frame = await self.views.directory(
                PageParams.model_validate(origin.state.params), back=True
            )
        elif origin.state.route == DETAIL:
            try:
                frame = await self.views.detail(
                    DetailParams.model_validate(origin.state.params).identifier, back=True
                )
            except ProxyUnavailable:
                await self.restore_directory(origin, message_id)
                return
        elif origin.state.route == HOME:
            frame = await home_screen(self.views.copy.content)
        else:
            raise NavigationUnavailable()
        await self.show(origin.actor_id, frame, parent=origin.parent_token, message_id=message_id)

    async def saved(self, form: Form, result: str, message_id: int) -> None:
        origin, _ = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.administrator
        )
        if form.request.action == "add":
            frame = await self.views.detail(int(result), back=True)
            await self.show(form.actor_id, frame, parent=origin.token, message_id=message_id)
        elif form.request.action == "remove":
            await self.restore_directory(origin, message_id)
        else:
            await self.restore(origin, message_id)

    async def restore_directory(self, origin: View, message_id: int) -> None:
        if origin.parent_token is None:
            raise NavigationUnavailable()
        directory, _ = await administrative_origin(
            self.publisher, origin.actor_id, origin.parent_token, self.administrator
        )
        if directory.state.route != DIRECTORY:
            raise NavigationUnavailable()
        await self.restore(directory, message_id)
