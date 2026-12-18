"""Source-specific choices reuse common save/edit/cancel and contextual restoration."""

from datetime import UTC, datetime

from sui_bot.external_sources.edit_models import EditUnavailable, Form, Request
from sui_bot.external_sources.editing import SourceEdits
from sui_bot.external_sources.models import SourceCapacity, SourceConflict, SourceUnavailable
from sui_bot.interaction.models import InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.confirmed_forms import ConfirmedFormActions
from sui_bot.telegram.external_sources.admin import SourceAdmin
from sui_bot.telegram.external_sources.input import SourceInput
from sui_bot.telegram.external_sources.params import DETAIL, DIRECTORY, ChoiceParams, DetailParams
from sui_bot.telegram.form_input import TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, update_id
from sui_bot.telegram.form_params import InputFormParams
from sui_bot.telegram.locks import ActorLocks


class SourceForms:
    def __init__(self, edits: SourceEdits, browser: SourceAdmin, locks: ActorLocks) -> None:
        self.edits, self.browser, self.copy = edits, browser, browser.views.copy
        self.input = SourceInput(
            TextFormRuntime(
                browser.publisher, self.copy, edits.inputs, locks, browser.administrator
            ),
            edits,
            self.show,
            self.checking,
        )
        self.actions = ConfirmedFormActions[Form](
            browser.publisher,
            edits,
            browser.administrator,
            browser.restore,
            self.show,
            (EditUnavailable, InputUnavailable),
            saved=browser.saved,
        )

    async def begin(self, action: ResolvedAction) -> None:
        self.browser.require(action.view)
        value = dict(action.params)
        if action.view.state.route == DETAIL:
            detail = DetailParams.model_validate(action.view.state.params)
            value.update(target=detail.identifier, revision=detail.revision)
        elif action.view.state.route != DIRECTORY:
            raise NavigationUnavailable()
        value["action"] = action.name
        form = await self.edits.begin(
            action.view, Request.model_validate(value), update_id(action), now=datetime.now(UTC)
        )
        await self.show(form)

    async def show(self, form: Form, *, page: int = 0, checking: bool = False) -> None:
        origin, message_id = await administrative_origin(
            self.browser.publisher, form.actor_id, form.origin_token, self.browser.administrator
        )
        if checking:
            screen = await self.browser.views.waiting(form, "source.checking")
        else:
            if form.phase == "preview" and form.request.action not in {"add", "name"}:
                waiting = await self.browser.views.waiting(form, "source.preview.checking")
                await self.browser.show(
                    form.actor_id, waiting, parent=origin.token, message_id=message_id
                )
            screen = await self.browser.views.form(form, page=page)
        await self.browser.show(form.actor_id, screen, parent=origin.token, message_id=message_id)

    async def checking(self, form: Form) -> None:
        await self.show(form, checking=True)

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.browser.require(action.view)
        try:
            await self._act(action, data, message_id)
        except SourceConflict:
            return await self.copy.text("source.conflict")
        except SourceCapacity:
            return await self.copy.text("source.capacity")
        except EditUnavailable, SourceUnavailable, InputUnavailable:
            return await self.copy.text("source.unavailable")
        return None

    async def _act(self, action: ResolvedAction, data: str, message_id: int) -> None:
        if action.name in {"back", "close", "save", "edit"}:
            await self.actions.act(action, data, message_id)
            return
        params = InputFormParams.model_validate(action.view.state.params)
        choice = ChoiceParams.model_validate(action.params)
        now, actor = datetime.now(UTC), action.view.actor_id
        if action.name in {"refresh", "previous", "next"}:
            await self.edits.inputs.record_update(actor, update_id(action), now=now)
            form = await self.edits.get(params.form_id, actor, now=now)
            if form.phase == "saved" and form.result_key is not None:
                await self.browser.saved(form, form.result_key, message_id)
                return
        else:
            command = "offer" if action.name.startswith("offer_") else action.name
            form = await self.edits.choose(
                params.form_id,
                actor,
                params.revision,
                update_id(action),
                command,
                key=choice.key,
                now=now,
            )
        await self.show(form, page=choice.page)
