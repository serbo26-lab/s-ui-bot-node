"""One administrative confirmation freezes one message; card editing cannot undo delivery."""

from datetime import UTC, datetime

from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message, Update

from sui_bot.direct_messages.delivery import DirectDeliveries
from sui_bot.direct_messages.forms import DirectMessages
from sui_bot.direct_messages.models import DirectMessageUnavailable, Form
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.direct_messages.input import DirectMessageInput
from sui_bot.telegram.direct_messages.params import PREFIX, FormParams
from sui_bot.telegram.direct_messages.views import DirectMessageViews
from sui_bot.telegram.form_input import TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, leave_form, update_id
from sui_bot.telegram.profiles.controller import ProfileController
from sui_bot.telegram.profiles.views import PROFILE, ProfileParams


class DirectMessageController(AdminScreens):
    def __init__(
        self,
        forms: DirectMessages,
        views: DirectMessageViews,
        delivery: DirectDeliveries,
        runtime: TextFormRuntime,
    ) -> None:
        super().__init__(runtime.publisher, runtime.administrator)
        self.forms, self.views, self.delivery = forms, views, delivery
        self.profiles: ProfileController | None = None
        self.input = DirectMessageInput(runtime, forms, self.show_form)

    async def from_profile(self, action: ResolvedAction, _data: str, _message_id: int) -> None:
        self.require(action.view)
        if action.view.state.route != PROFILE or action.name != "direct_message":
            raise NavigationUnavailable()
        identifier = ProfileParams.model_validate(action.view.state.params).telegram_id
        selected = await self.forms.recipients.lookup(str(identifier))
        if isinstance(selected, str) or selected.telegram_id != identifier:
            raise NavigationUnavailable()
        form = await self.forms.begin(
            action.view, update_id(action), now=datetime.now(UTC), recipient=selected
        )
        await self.show_form(form)

    async def from_admin(self, action: ResolvedAction, _data: str, _message_id: int) -> None:
        self.require(action.view)
        if action.view.state.route != HOME or action.name != "direct_message":
            raise NavigationUnavailable()
        form = await self.forms.begin(action.view, update_id(action), now=datetime.now(UTC))
        await self.show_form(form)

    async def show_form(self, form: Form, params: FormParams | None = None) -> None:
        origin, message_id = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.administrator
        )
        selected = params or FormParams(form_id=form.id, revision=form.revision)
        await self.show(
            form.actor_id,
            await self.views.build(form, selected),
            parent=origin.token,
            message_id=message_id,
        )

    async def restore(self, origin: View, message_id: int) -> None:
        self.require(origin)
        if origin.state.route == PROFILE and self.profiles:
            await self.profiles.restore(origin, message_id)
            return
        if origin.state.route != HOME:
            raise NavigationUnavailable()
        await self.show(
            origin.actor_id,
            await home_screen(self.views.copy.content),
            parent=origin.parent_token,
            message_id=message_id,
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.require(action.view)
        params = FormParams.model_validate(action.view.state.params)
        try:
            if action.name in {"back", "close"}:
                await self._leave(action, data, message_id, params)
            elif action.name == "confirm":
                return await self._confirm(action, params)
            else:
                await self._change(action, params)
        except DirectMessageUnavailable, InputUnavailable:
            return await self.views.copy.text(PREFIX + ".unavailable")
        return None

    async def _leave(
        self, action: ResolvedAction, data: str, message_id: int, params: FormParams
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
            message_id,
            cancel,
            self.restore,
            (DirectMessageUnavailable, InputUnavailable),
        )

    async def _confirm(self, action: ResolvedAction, params: FormParams) -> str | None:
        actor, now = action.view.actor_id, datetime.now(UTC)
        job = await self.forms.confirm(
            params.form_id, actor, params.revision, update_id(action), now=now
        )
        await self.delivery.advance(job)
        try:
            await self.show_form(await self.forms.get(params.form_id, actor, now=now))
        except TelegramAPIError, NavigationUnavailable:
            return await self.views.copy.text(PREFIX + ".result_stored")
        return None

    async def _change(self, action: ResolvedAction, params: FormParams) -> None:
        actor, now = action.view.actor_id, datetime.now(UTC)
        form = await self.forms.get(params.form_id, actor, now=now)
        if action.name == "edit":
            form = await self.forms.input_again(
                form.id, actor, params.revision, update_id(action), now=now
            )
            params = FormParams(form_id=form.id, revision=form.revision)
        elif action.name.startswith("choose_"):
            identifier = action.params.get("telegram_id")
            if type(identifier) is not int:
                raise NavigationUnavailable()
            form = await self.forms.choose(
                form.id, actor, params.revision, update_id(action), identifier, now=now
            )
            params = FormParams(form_id=form.id, revision=form.revision)
        elif action.name in {
            "refresh",
            "matches_next",
            "matches_first",
            "text_previous",
            "text_next",
        }:
            await self.forms.inputs.record_update(actor, update_id(action), now=now)
            params = FormParams.model_validate({**params.model_dump(mode="json"), **action.params})
            if form.phase == "saved" and form.delivery_job is not None:
                await self.delivery.advance(form.delivery_job)
        else:
            raise NavigationUnavailable()
        await self.show_form(form, params)

    async def capture(
        self, message: Message, input_context: InputContext, event_update: Update
    ) -> None:
        await self.input.capture(message, input_context, event_update)
