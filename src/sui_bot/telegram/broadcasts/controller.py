"""Administrative navigation composes drafts, native previews and frozen delivery receipts."""

from datetime import UTC, datetime

from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message, Update

from sui_bot.broadcasts.audiences import Audience
from sui_bot.broadcasts.forms import BroadcastForms
from sui_bot.broadcasts.models import AudienceChanged, BroadcastUnavailable, Form
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.subscriptions.catalog import CatalogChanged
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.broadcasts.delivery import BroadcastDeliveries
from sui_bot.telegram.broadcasts.input import BroadcastInput
from sui_bot.telegram.broadcasts.params import FormParams
from sui_bot.telegram.broadcasts.views import BroadcastViews
from sui_bot.telegram.form_input import TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, leave_form, update_id
from sui_bot.trials.models import TrialUnavailable
from sui_bot.users.access import AccessUnavailable

OBSERVATION_ERRORS = (PanelError, CatalogChanged, TrialUnavailable, AccessUnavailable)


class BroadcastController(AdminScreens):
    def __init__(
        self,
        forms: BroadcastForms,
        views: BroadcastViews,
        delivery: BroadcastDeliveries,
        runtime: TextFormRuntime,
    ) -> None:
        super().__init__(runtime.publisher, runtime.administrator)
        self.forms, self.views, self.delivery = forms, views, delivery
        self.input = BroadcastInput(runtime, forms, self.show_form)

    async def from_admin(self, action: ResolvedAction, _data: str, _message: int) -> None:
        self.require(action.view)
        if action.view.state.route != HOME or action.name != "broadcast":
            raise NavigationUnavailable()
        await self.show_form(
            await self.forms.begin(action.view, update_id(action), now=datetime.now(UTC))
        )

    async def show_form(self, form: Form) -> None:
        origin, message = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.administrator
        )
        failed = False
        if form.phase == "preview":
            try:
                form = await self.forms.review(form, now=datetime.now(UTC))
                if form.preview_job is not None:
                    await self.delivery.advance(form.preview_job)
            except OBSERVATION_ERRORS:
                failed = True
        await self.show(
            form.actor_id,
            await self.views.build(form, observation_failed=failed),
            parent=origin.token,
            message_id=message,
        )

    async def restore(self, origin: View, message: int) -> None:
        self.require(origin)
        if origin.state.route != HOME:
            raise NavigationUnavailable()
        await self.show(
            origin.actor_id,
            await home_screen(self.views.copy.content),
            parent=origin.parent_token,
            message_id=message,
        )

    async def act(self, action: ResolvedAction, data: str, message: int) -> str | None:
        self.require(action.view)
        params = FormParams.model_validate(action.view.state.params)
        try:
            if action.name in {"back", "close"}:
                await self._leave(action, data, message, params)
            elif action.name == "confirm":
                return await self._confirm(action, params)
            else:
                await self._change(action, params)
        except AudienceChanged:
            return await self.views.copy.text("broadcast.audience_changed")
        except OBSERVATION_ERRORS:
            return await self.views.copy.text("broadcast.observation_unavailable")
        except BroadcastUnavailable, InputUnavailable:
            return await self.views.copy.text("broadcast.unavailable")
        return None

    async def _leave(
        self, action: ResolvedAction, data: str, message: int, params: FormParams
    ) -> None:
        async def cancel() -> None:
            await self.forms.cancel(
                params.form_id,
                action.view.actor_id,
                params.revision,
                update_id(action),
                now=datetime.now(UTC),
            )

        await leave_form(
            self.publisher,
            action,
            data,
            message,
            cancel,
            self.restore,
            (BroadcastUnavailable, InputUnavailable),
        )

    async def _confirm(self, action: ResolvedAction, params: FormParams) -> str | None:
        actor, now = action.view.actor_id, datetime.now(UTC)
        await self.forms.confirm(params.form_id, actor, params.revision, update_id(action), now=now)
        try:
            await self.show_form(await self.forms.get(params.form_id, actor, now=now))
        except TelegramAPIError, NavigationUnavailable:
            return await self.views.copy.text("broadcast.result_stored")
        return await self.views.copy.text("broadcast.queued")

    async def _change(self, action: ResolvedAction, params: FormParams) -> None:
        actor, now = action.view.actor_id, datetime.now(UTC)
        form = await self.forms.get(params.form_id, actor, now=now)
        if form.phase != "preview" and action.name == "refresh":
            await self.forms.inputs.record_update(actor, update_id(action), now=now)
        else:
            selected = None
            name = action.name
            if name.startswith("audience_"):
                value = action.params.get("audience")
                if not isinstance(value, str):
                    raise NavigationUnavailable()
                selected = Audience(value)
                name = "audience"
            form = await self.forms.change(
                form.id, actor, params.revision, update_id(action), name, now=now, audience=selected
            )
        await self.show_form(form)

    async def capture(
        self, message: Message, input_context: InputContext, event_update: Update
    ) -> None:
        await self.input.capture(message, input_context, event_update)
