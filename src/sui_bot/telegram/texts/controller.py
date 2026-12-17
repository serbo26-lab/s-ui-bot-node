"""Text navigation restores the actual administrative source with refreshed SQL revisions."""

from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime

from sui_bot.content.editing.models import TextEditUnavailable, TextForm
from sui_bot.content.repository import ContentConflict
from sui_bot.content.templates import TEMPLATES
from sui_bot.interaction.models import InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.form_navigation import administrative_origin
from sui_bot.telegram.navigation import ActionHandler
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.texts.params import DIRECTORY, SLOT, SlotParams
from sui_bot.telegram.texts.views import TextViews


class TextController(AdminScreens):
    def __init__(
        self,
        views: TextViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        begin_edit: Callable[[ResolvedAction], Awaitable[None]],
        *,
        restore_origin: Callable[[View, int], Awaitable[None]] | None = None,
        entries: Mapping[str, ActionHandler] | None = None,
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.begin_edit = views, begin_edit
        self.restore_origin = restore_origin
        self.entries = dict(entries or {})

    async def open_slot(self, origin: View, key: str, message_id: int) -> None:
        self.require(origin)
        template = await self.views.content.snapshot(key)
        frame = await self.views.slot(SlotParams(key=key, revision=template.revision), back=True)
        await self.show(origin.actor_id, frame, parent=origin.token, message_id=message_id)

    async def from_admin(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        self.require(action.view)
        await self.show(
            action.view.actor_id,
            await self.views.directory(back=True),
            parent=action.view.token,
            message_id=message_id,
        )
        return None

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        if action.view.state.route == DIRECTORY and action.name in self.entries:
            return await self.entries[action.name](action, data, message_id)
        try:
            if action.name == "close":
                await self.publisher.close(
                    data,
                    action.view.actor_id,
                    message_id,
                    now=datetime.now(UTC),
                    administrator=True,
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
            elif action.name == "edit" and action.view.state.route == SLOT:
                await self.begin_edit(action)
            else:
                await self._browse(action, message_id)
        except ContentConflict:
            return await self.views.copy.text("texts.conflict")
        except KeyError, TextEditUnavailable, InputUnavailable:
            return await self.views.copy.text("texts.unavailable")
        return None

    async def _browse(self, action: ResolvedAction, message_id: int) -> None:
        view = action.view
        parent: str | None
        if view.state.route == DIRECTORY and action.name.startswith("group_"):
            frame = await self.views.directory(back=True, group=action.params["group"])
            await self.show(view.actor_id, frame, parent=view.token, message_id=message_id)
            return
        if view.state.route == DIRECTORY and action.name.startswith("slot_"):
            key = action.params.get("key")
            if not isinstance(key, str) or key not in TEMPLATES:
                raise NavigationUnavailable()
            current = await self.views.content.snapshot(key)
            params = SlotParams(key=key, revision=current.revision)
            parent = view.token
        elif view.state.route == SLOT and action.name in {
            "refresh",
            "text_previous",
            "text_next",
            "template",
            "result",
        }:
            params = SlotParams.model_validate({**view.state.params, **action.params})
            parent = view.parent_token
        else:
            raise NavigationUnavailable()
        await self.show(
            view.actor_id,
            await self.views.slot(params, back=parent is not None),
            parent=parent,
            message_id=message_id,
        )

    async def restore(self, origin: View, message_id: int) -> None:
        self.require(origin)
        back = origin.parent_token is not None
        if origin.state.route == HOME:
            frame = await home_screen(
                self.views.copy.content, interface=bool(origin.state.params.get("interface"))
            )
        elif origin.state.route == DIRECTORY:
            frame = await self.views.directory(back=back, group=origin.state.params.get("group"))
        elif origin.state.route == SLOT:
            frame = await self.views.slot(SlotParams.model_validate(origin.state.params), back=back)
        elif self.restore_origin is not None:
            await self.restore_origin(origin, message_id)
            return
        else:
            raise NavigationUnavailable()
        await self.show(origin.actor_id, frame, parent=origin.parent_token, message_id=message_id)

    async def saved(self, form: TextForm, key: str, message_id: int) -> None:
        origin, _ = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.administrator
        )
        if origin.state.route != SLOT or SlotParams.model_validate(origin.state.params).key != key:
            raise NavigationUnavailable()
        await self.restore(origin, message_id)
