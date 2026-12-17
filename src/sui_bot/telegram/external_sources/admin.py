"""Source browsing retains its sales origin and exact list page after confirmed edits."""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime

from sui_bot.external_sources.edit_models import Form
from sui_bot.external_sources.models import SourceConflict, SourceUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.catalog.params import SALES
from sui_bot.telegram.content import document_text
from sui_bot.telegram.external_sources.params import DETAIL, DIRECTORY, DetailParams, PageParams
from sui_bot.telegram.external_sources.views import SourceViews
from sui_bot.telegram.form_navigation import administrative_origin
from sui_bot.telegram.screens import ScreenPublisher

COMMANDS = frozenset({"add", "name", "input", "enabled", "assignment", "remove"})


class SourceAdmin(AdminScreens):
    def __init__(
        self,
        views: SourceViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        begin: Callable[[ResolvedAction], Awaitable[None]],
        check: Callable[[int], Awaitable[None]],
        restore_parent: Callable[[View, int], Awaitable[None]],
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.begin, self.check = views, begin, check
        self.restore_parent = restore_parent

    async def from_sales(self, action: ResolvedAction, message_id: int) -> None:
        self.require(action.view)
        if action.view.state.route != SALES or action.name != "sources":
            raise NavigationUnavailable()
        await self.show(
            action.view.actor_id,
            await self.views.directory(PageParams(), back=True),
            parent=action.view.token,
            message_id=message_id,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        try:
            await self._act(action, data, message_id)
        except SourceConflict:
            return await self.views.copy.text("source.conflict")
        except SourceUnavailable:
            return await self.views.copy.text("source.unavailable")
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
        elif action.name in COMMANDS:
            await self.begin(action)
        elif action.name == "check" and view.state.route == DETAIL:
            await self._check(view, message_id)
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
            if view.state.route == DIRECTORY:
                params_page = PageParams.model_validate({**view.state.params, **action.params})
                await self.show(
                    view.actor_id,
                    await self.views.directory(params_page, back=True),
                    parent=view.parent_token,
                    message_id=message_id,
                )
            elif view.state.route == DETAIL and action.name == "refresh":
                await self.restore(view, message_id)
            else:
                raise NavigationUnavailable()
        else:
            raise NavigationUnavailable()

    async def _check(self, view: View, message_id: int) -> None:
        identifier = DetailParams.model_validate(view.state.params).identifier
        frame = await self.views.detail(identifier, back=True)
        frame = replace(
            frame,
            body=document_text(await self.views.copy.content.get("source.checking"), frame.body),
        )
        await self.show(view.actor_id, frame, parent=view.parent_token, message_id=message_id)
        try:
            await self.check(identifier)
        except SourceConflict, SourceUnavailable:
            await self.restore(view, message_id)
            raise
        await self.restore(view, message_id)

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
            except SourceUnavailable:
                await self.restore_directory(origin, message_id)
                return
        else:
            await self.restore_parent(origin, message_id)
            return
        await self.show(origin.actor_id, frame, parent=origin.parent_token, message_id=message_id)

    async def restore_directory(self, origin: View, message_id: int) -> None:
        if origin.parent_token is None:
            raise NavigationUnavailable()
        directory, _ = await administrative_origin(
            self.publisher, origin.actor_id, origin.parent_token, self.administrator
        )
        if directory.state.route != DIRECTORY:
            raise NavigationUnavailable()
        await self.restore(directory, message_id)

    async def saved(self, form: Form, result: str, message_id: int) -> None:
        origin, _ = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.administrator
        )
        if form.request.action == "add":
            await self.show(
                form.actor_id,
                await self.views.detail(int(result), back=True),
                parent=origin.token,
                message_id=message_id,
            )
        elif form.request.action == "remove":
            await self.restore_directory(origin, message_id)
        else:
            await self.restore(origin, message_id)
