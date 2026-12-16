"""Trial settings reuse administrative navigation, SQL text editing and saved forms."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sui_bot.content.models import RichText
from sui_bot.features.models import FeatureConflict, FeatureUnavailable
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.catalog.params import SALES
from sui_bot.telegram.form_input import Captured, InputCopy, TextFormInput, TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, leave_form, update_id
from sui_bot.telegram.form_params import InputFormParams
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.trials.basis_views import PREVIEW, PreviewParams, TrialBasisViews
from sui_bot.telegram.trials.settings_views import SETTINGS, SettingsParams, TrialSettingsViews
from sui_bot.trials.models import TrialUnavailable
from sui_bot.trials.settings import SettingField, SettingsConflict, SettingsUnavailable
from sui_bot.trials.settings_store import SettingsForm

UNAVAILABLE = "trial.admin.unavailable"


class TrialSettingsController(AdminScreens):
    def __init__(
        self,
        views: TrialSettingsViews,
        publisher: ScreenPublisher,
        administrator: Callable[[int], bool],
        locks: ActorLocks,
        restore_origin: Callable[[View, int], Awaitable[None]],
        open_text: Callable[[View, str, int], Awaitable[None]],
        basis: TrialBasisViews,
    ) -> None:
        super().__init__(publisher, administrator)
        self.views, self.edits, self.copy = views, views.edits, views.copy
        self.restore_origin, self.open_text = restore_origin, open_text
        self.basis = basis

        async def capture(
            context: InputContext, value: RichText | None, source_update: int, now: datetime
        ) -> Captured[SettingsForm]:
            return await self.edits.capture(
                context, value.text if value is not None else None, source_update, now=now
            )

        self.input = TextFormInput[SettingsForm](
            TextFormRuntime(publisher, self.copy, self.edits.inputs, locks, administrator),
            capture,
            self.show_form,
            InputCopy("trial.admin.invalid", "trial.admin.use_review", UNAVAILABLE),
            (SettingsUnavailable, SettingsConflict, TrialUnavailable, FeatureUnavailable),
        )

    async def from_sales(self, action: ResolvedAction, message_id: int) -> None:
        self.require(action.view)
        if action.view.state.route != SALES or action.name != "trial":
            raise NavigationUnavailable()
        try:
            await self.show(
                action.view.actor_id,
                await self.views.frame(back=True),
                parent=action.view.token,
                message_id=message_id,
            )
        except TrialUnavailable, FeatureUnavailable:
            raise NavigationUnavailable() from None

    async def restore(self, origin: View, message_id: int) -> None:
        self.require(origin)
        if origin.state.route == PREVIEW:
            await self.show(
                origin.actor_id,
                await self.basis.frame(PreviewParams.model_validate(origin.state.params)),
                parent=origin.parent_token,
                message_id=message_id,
            )
            return
        if origin.state.route != SETTINGS:
            await self.restore_origin(origin, message_id)
            return
        await self.show(
            origin.actor_id,
            await self.views.frame(back=origin.parent_token is not None),
            parent=origin.parent_token,
            message_id=message_id,
        )

    async def show_form(self, form: SettingsForm) -> None:
        origin, message_id = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.administrator
        )
        if origin.state.route != SETTINGS:
            raise NavigationUnavailable()
        await self.show(
            form.actor_id, await self.views.form(form), parent=origin.token, message_id=message_id
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        try:
            if action.view.state.route == SETTINGS:
                await self._settings(action, data, message_id)
            elif action.view.state.route == PREVIEW:
                await self._preview(action, data, message_id)
            else:
                await self._form(action, data, message_id)
        except SettingsConflict, FeatureConflict:
            return await self.copy.text("trial.admin.conflict")
        except SettingsUnavailable, TrialUnavailable, FeatureUnavailable, InputUnavailable:
            return await self.copy.text(UNAVAILABLE)
        return None

    async def _settings(self, action: ResolvedAction, data: str, message_id: int) -> None:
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
        elif action.name == "refresh":
            await self.restore(view, message_id)
        elif action.name == "description":
            await self.open_text(view, "trial.description", message_id)
        elif action.name == "preview":
            await self.show(
                view.actor_id,
                await self.basis.frame(PreviewParams()),
                parent=view.token,
                message_id=message_id,
            )
        elif action.name in SettingField:
            params = SettingsParams.model_validate(view.state.params)
            form = await self.edits.begin(
                view,
                SettingField(action.name),
                params.revision,
                params.policy,
                update_id(action),
                now=datetime.now(UTC),
            )
            await self.show_form(form)
        else:
            raise NavigationUnavailable()

    async def _preview(self, action: ResolvedAction, data: str, message_id: int) -> None:
        if action.name in {"back", "close"}:
            await self._settings(action, data, message_id)
        elif action.name in {"refresh", "text_previous", "text_next"}:
            params = PreviewParams.model_validate({**action.view.state.params, **action.params})
            await self.show(
                action.view.actor_id,
                await self.basis.frame(params),
                parent=action.view.parent_token,
                message_id=message_id,
            )
        else:
            raise NavigationUnavailable()

    async def _form(self, action: ResolvedAction, data: str, message_id: int) -> None:
        params = InputFormParams.model_validate(action.view.state.params)
        actor_id, now = action.view.actor_id, datetime.now(UTC)
        if action.name in {"back", "close"}:

            async def cancel() -> None:
                await self.edits.cancel(
                    params.form_id, actor_id, params.revision, update_id(action), now=now
                )

            await leave_form(
                self.publisher,
                action,
                data,
                message_id,
                cancel,
                self.restore,
                (SettingsUnavailable, InputUnavailable),
            )
        elif action.name == "save":
            form = await self.edits.get(params.form_id, actor_id, now=now)
            await self.edits.save(form.id, actor_id, params.revision, update_id(action), now=now)
            origin, _ = await administrative_origin(
                self.publisher, actor_id, form.origin_token, self.administrator
            )
            await self.restore(origin, message_id)
        elif action.name == "edit":
            await self.show_form(
                await self.edits.input_again(
                    params.form_id, actor_id, params.revision, update_id(action), now=now
                )
            )
        else:
            raise NavigationUnavailable()
