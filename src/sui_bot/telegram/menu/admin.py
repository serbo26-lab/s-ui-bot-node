"""One administrative policy card previews explicit targets before conditional save."""

from collections.abc import Callable
from datetime import UTC, datetime

from pydantic import Field, JsonValue

from sui_bot.content.rendering import render
from sui_bot.features.models import Feature, FeatureConflict, FeatureUnavailable, PolicyRevision
from sui_bot.features.repository import FeatureRepository
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View, ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_navigation import administrative_origin
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.menu.keyboard import MenuKeyboard
from sui_bot.telegram.menu.receipts.models import Reason
from sui_bot.telegram.menu.refresh import MenuRefresh
from sui_bot.telegram.screens import Screen, ScreenButton, ScreenPublisher

MENU_SETTINGS = "admin.menu"
MENU_CONFIRM = "admin.menu.confirm"


class SettingsParams(Params):
    revision: PolicyRevision


class ChangeParams(SettingsParams):
    feature: Feature
    enabled: bool = Field(strict=True)


class MenuAdmin(AdminScreens):
    def __init__(
        self,
        copy: SqlCopy,
        policy: FeatureRepository,
        keyboard: MenuKeyboard,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        refresh: MenuRefresh,
    ) -> None:
        super().__init__(publisher, administrator)
        self.copy, self.policy, self.keyboard = copy, policy, keyboard
        self.refresh = refresh

    async def frame(self, *, back: bool) -> Screen:
        current = await self.policy.get()
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}, "preview": {}}
        buttons: list[ScreenButton] = []
        row_copy = await self.copy.content.get("menu.settings.row")
        names = await self.copy.content.get_many(
            tuple("menu.feature." + item.value for item in Feature)
        )
        statuses = {
            True: await self.copy.content.get("information.link.on"),
            False: await self.copy.content.get("information.link.off"),
        }
        for index, (feature, name) in enumerate(zip(Feature, names, strict=True)):
            action = "toggle_" + str(index)
            actions[action] = {"feature": feature.value, "enabled": not current.enabled(feature)}
            label = render(row_copy, {"status": statuses[current.enabled(feature)], "name": name})
            buttons.append(ScreenButton(label.text, action))
        rows = [tuple(buttons[index : index + 2]) for index in range(0, len(buttons), 2)]
        rows.append((await controls.button(self.copy, "menu.settings.preview", "preview"),))
        rows.append((await controls.button(self.copy, "texts.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("menu.settings.title"),
            await self.copy.content.get("menu.settings.body"),
            ViewState(
                route=MENU_SETTINGS,
                params=SettingsParams(revision=current.revision).model_dump(mode="json"),
                actions=actions,
            ),
            tuple(rows),
        )

    async def confirmation(self, params: ChangeParams) -> Screen:
        rows: list[tuple[ScreenButton, ...]] = [
            (await controls.button(self.copy, "menu.settings.save", "confirm"),)
        ]
        await controls.tail(self.copy, rows, back=True, back_key="texts.cancel")
        return Screen(
            await self.copy.content.get("menu.settings.confirm.title"),
            await self.copy.fill(
                "menu.settings.confirm.body",
                name=await self.copy.content.get("menu.feature." + params.feature.value),
                status=await self.copy.content.get(
                    "information.enabled" if params.enabled else "information.disabled"
                ),
                explanation=await self.copy.content.get("menu.explanation." + params.feature.value),
            ),
            ViewState(
                route=MENU_CONFIRM, params=params.model_dump(mode="json"), actions={"confirm": {}}
            ),
            tuple(rows),
        )

    async def from_admin(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        self.require(action.view)
        try:
            await self.show(
                action.view.actor_id,
                await self.frame(back=True),
                parent=action.view.token,
                message_id=message_id,
            )
        except FeatureUnavailable:
            return await self.copy.text("menu.settings.unavailable")
        return None

    async def restore(self, origin: View, message_id: int) -> None:
        self.require(origin)
        if origin.state.route == HOME:
            frame = await home_screen(
                self.copy.content, interface=bool(origin.state.params.get("interface"))
            )
        elif origin.state.route == MENU_SETTINGS:
            frame = await self.frame(back=origin.parent_token is not None)
        else:
            raise NavigationUnavailable()
        await self.show(origin.actor_id, frame, parent=origin.parent_token, message_id=message_id)

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        try:
            await self._act(action, data, message_id)
        except FeatureConflict:
            return await self.copy.text("menu.settings.conflict")
        except FeatureUnavailable:
            return await self.copy.text("menu.settings.unavailable")
        return None

    async def _act(self, action: ResolvedAction, data: str, message_id: int) -> None:
        view = action.view
        if action.name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
        elif action.name == "back":
            parent = await self.publisher.navigation.parent(
                data,
                view.actor_id,
                view.actor_id,
                message_id,
                now=datetime.now(UTC),
                administrator=True,
            )
            await self.restore(parent, message_id)
        elif view.state.route == MENU_SETTINGS:
            await self._settings(action, message_id)
        elif view.state.route == MENU_CONFIRM and action.name == "confirm":
            params = ChangeParams.model_validate(view.state.params)
            if view.parent_token is None:
                raise NavigationUnavailable()
            origin, _ = await administrative_origin(
                self.publisher, view.actor_id, view.parent_token, self.administrator
            )
            if origin.state.route != MENU_SETTINGS:
                raise NavigationUnavailable()
            await self.policy.configure(
                params.feature, params.enabled, expected_revision=params.revision
            )
            await self.restore(origin, message_id)
        else:
            raise NavigationUnavailable()

    async def _settings(self, action: ResolvedAction, message_id: int) -> None:
        view = action.view
        if action.name.startswith("toggle_"):
            params = ChangeParams.model_validate({**view.state.params, **action.params})
            if (await self.policy.get()).revision != params.revision:
                raise FeatureConflict()
            await self.show(
                view.actor_id,
                await self.confirmation(params),
                parent=view.token,
                message_id=message_id,
            )
        elif action.name == "refresh":
            await self.restore(view, message_id)
        elif action.name == "preview":
            await self.refresh.show(
                view.actor_id,
                await self.copy.content.get("menu.settings.preview.body"),
                await self.keyboard.build(view.actor_id),
                reason=Reason.EXPLICIT,
                update_id=action.source_update_id,
            )
        else:
            raise NavigationUnavailable()
