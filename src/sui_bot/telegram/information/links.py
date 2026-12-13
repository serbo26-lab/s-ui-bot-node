"""Link management restores original information/list context after every command."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.information.editing.models import LinkForm
from sui_bot.information.models import InformationConflict, InformationUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.form_navigation import administrative_origin
from sui_bot.telegram.information.link_params import (
    DETAIL,
    DIRECTORY,
    DetailParams,
    DirectoryParams,
)
from sui_bot.telegram.information.link_views import LinkViews
from sui_bot.telegram.screens import ScreenPublisher


class LinkController(AdminScreens):
    def __init__(
        self,
        views: LinkViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        begin: Callable[[ResolvedAction], Awaitable[None]],
        restore_external: Callable[[View, int], Awaitable[None]],
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.begin, self.restore_external = views, begin, restore_external

    async def open(self, origin: View, message_id: int) -> None:
        self.require(origin)
        await self.show(
            origin.actor_id,
            await self.views.directory(DirectoryParams(), back=True),
            parent=origin.token,
            message_id=message_id,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        try:
            await self._act(action, data, message_id)
        except InformationConflict:
            return await self.views.copy.text("information.conflict")
        except InformationUnavailable:
            return await self.views.copy.text("information.link.unavailable")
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
        elif action.name in {"add", "label", "url", "visibility", "remove", "up", "down"}:
            await self.begin(action)
        elif view.state.route == DIRECTORY:
            await self._directory_action(action, message_id)
        elif view.state.route == DETAIL and action.name == "refresh":
            await self.restore(view, message_id)
        else:
            raise NavigationUnavailable()

    async def _directory_action(self, action: ResolvedAction, message_id: int) -> None:
        view = action.view
        parent: str | None
        if action.name.startswith("link_"):
            identifier = action.params.get("identifier")
            if not isinstance(identifier, str):
                raise NavigationUnavailable()
            frame = await self.views.detail(identifier, back=True)
            parent = view.token
        elif action.name in {"refresh", "previous", "next"}:
            params = DirectoryParams.model_validate({**view.state.params, **action.params})
            frame = await self.views.directory(params, back=view.parent_token is not None)
            parent = view.parent_token
        else:
            raise NavigationUnavailable()
        await self.show(view.actor_id, frame, parent=parent, message_id=message_id)

    async def restore(self, origin: View, message_id: int) -> None:
        self.require(origin)
        if origin.state.route == DIRECTORY:
            frame = await self.views.directory(
                DirectoryParams.model_validate(origin.state.params),
                back=origin.parent_token is not None,
            )
        elif origin.state.route == DETAIL:
            frame = await self.views.detail(
                DetailParams.model_validate(origin.state.params).identifier,
                back=origin.parent_token is not None,
            )
        else:
            await self.restore_external(origin, message_id)
            return
        await self.show(origin.actor_id, frame, parent=origin.parent_token, message_id=message_id)

    async def saved(self, form: LinkForm, result: str, message_id: int) -> None:
        origin, _ = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.administrator
        )
        if form.request.action == "create" and origin.state.route == DIRECTORY:
            frame = await self.views.detail(result, back=True)
            await self.show(form.actor_id, frame, parent=origin.token, message_id=message_id)
        elif origin.state.route == DETAIL:
            if DetailParams.model_validate(origin.state.params).identifier != result:
                raise NavigationUnavailable()
            if form.request.action == "remove":
                if origin.parent_token is None:
                    raise NavigationUnavailable()
                directory, _ = await administrative_origin(
                    self.publisher, form.actor_id, origin.parent_token, self.administrator
                )
                if directory.state.route != DIRECTORY:
                    raise NavigationUnavailable()
                await self.restore(directory, message_id)
            else:
                await self.restore(origin, message_id)
        else:
            raise NavigationUnavailable()
