"""Reminder policy editing reuses shared input, confirmation and source navigation."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.content.models import RichText
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.reminders.fields import Field, Selection, Unit
from sui_bot.reminders.form_store import PolicyForm
from sui_bot.reminders.settings import SettingsConflict, SettingsUnavailable
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.confirmed_forms import ConfirmedFormActions
from sui_bot.telegram.form_input import Captured, InputCopy, TextFormInput, TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, update_id
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.reminders.params import HOME
from sui_bot.telegram.reminders.policy_views import (
    FORM,
    PREFIX,
    SETTINGS,
    STAGE,
    PolicyParams,
    ReminderPolicyViews,
    StageParams,
)
from sui_bot.telegram.screens import ScreenPublisher


class ReminderPolicyController(AdminScreens):
    def __init__(
        self,
        views: ReminderPolicyViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        locks: ActorLocks,
        restore_origin: Callable[[View, int], Awaitable[None]],
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.edits, self.copy = views, views.edits, views.copy
        self.restore_origin = restore_origin
        self.forms = ConfirmedFormActions[PolicyForm](
            publisher,
            self.edits,
            administrator,
            self.restore,
            self.show_form,
            (SettingsUnavailable, InputUnavailable),
        )

        async def capture(
            context: InputContext, value: RichText | None, source_update: int, now: datetime
        ) -> Captured[PolicyForm]:
            return await self.edits.capture(
                context, value.text if value is not None else None, source_update, now=now
            )

        self.input = TextFormInput[PolicyForm](
            TextFormRuntime(publisher, self.copy, self.edits.inputs, locks, administrator),
            capture,
            self.show_form,
            InputCopy(PREFIX + "invalid", PREFIX + "review", PREFIX + "unavailable"),
            (SettingsUnavailable, SettingsConflict),
        )

    async def open(self, action: ResolvedAction, message_id: int) -> str | None:
        self.require(action.view)
        if action.view.state.route != HOME or action.name != "settings":
            raise NavigationUnavailable()
        try:
            await self.show(
                action.view.actor_id,
                await self.views.frame(None, back=True),
                parent=action.view.token,
                message_id=message_id,
            )
        except SettingsUnavailable:
            return await self.copy.text(PREFIX + "unavailable")
        return None

    async def restore(self, origin: View, message_id: int) -> None:
        self.require(origin)
        if origin.state.route not in {SETTINGS, STAGE}:
            await self.restore_origin(origin, message_id)
            return
        stage = (
            StageParams.model_validate(origin.state.params).stage
            if origin.state.route == STAGE
            else None
        )
        await self.show(
            origin.actor_id,
            await self.views.frame(stage, back=origin.parent_token is not None),
            parent=origin.parent_token,
            message_id=message_id,
        )

    async def show_form(self, form: PolicyForm) -> None:
        origin, message = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.administrator
        )
        if origin.state.route not in {SETTINGS, STAGE}:
            raise NavigationUnavailable()
        await self.show(
            form.actor_id, await self.views.form(form), parent=origin.token, message_id=message
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        try:
            if action.view.state.route == FORM:
                await self.forms.act(action, data, message_id)
            else:
                await self._settings(action, data, message_id)
        except SettingsConflict:
            return await self.copy.text(PREFIX + "conflict")
        except SettingsUnavailable, InputUnavailable:
            return await self.copy.text(PREFIX + "unavailable")
        return None

    async def _settings(self, action: ResolvedAction, data: str, message_id: int) -> None:
        view = action.view
        if view.state.route not in {SETTINGS, STAGE}:
            raise NavigationUnavailable()
        if action.name == "refresh":
            await self.restore(view, message_id)
        elif action.name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
        elif action.name == "back":
            await self.restore(
                await self.publisher.navigation.parent(
                    data,
                    view.actor_id,
                    view.actor_id,
                    message_id,
                    now=datetime.now(UTC),
                    administrator=True,
                ),
                message_id,
            )
        elif view.state.route == SETTINGS and action.name.startswith("stage_"):
            params = StageParams.model_validate({**view.state.params, **action.params})
            await self.show(
                view.actor_id,
                await self.views.frame(params.stage, back=True),
                parent=view.token,
                message_id=message_id,
            )
        else:
            selection = self._selection(action)
            revision = PolicyParams.model_validate(
                {"revision": view.state.params["revision"]}
            ).revision
            await self.show_form(
                await self.edits.begin(
                    view, selection, revision, update_id(action), now=datetime.now(UTC)
                )
            )

    @staticmethod
    def _selection(action: ResolvedAction) -> Selection:
        if action.view.state.route == SETTINGS and action.name in {"paid", "trial"}:
            return Selection(Field(action.name))
        if action.view.state.route == STAGE:
            params = StageParams.model_validate(action.view.state.params)
            if action.name == "toggle":
                return Selection(Field.ENABLED, params.stage)
            if action.name in {"days", "hours"}:
                return Selection(Field.INTERVAL, params.stage, Unit(action.name))
        raise NavigationUnavailable()
