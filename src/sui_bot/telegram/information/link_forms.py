"""Plain label/URL input reuses native intake, review-only protection and durable exits."""

from datetime import UTC, datetime

from aiogram.types import Message, Update

from sui_bot.content.models import RichText
from sui_bot.information.editing.interaction import LinkEdits
from sui_bot.information.editing.models import LinkEditUnavailable, LinkForm, LinkRequest
from sui_bot.information.models import InformationConflict, InformationUnavailable
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.form_input import Captured, InputCopy, TextFormInput, TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, leave_form, update_id
from sui_bot.telegram.information.link_params import DETAIL, DIRECTORY, DetailParams, LinkFormParams
from sui_bot.telegram.information.links import LinkController
from sui_bot.telegram.locks import ActorLocks


class LinkForms:
    def __init__(self, edits: LinkEdits, browser: LinkController, locks: ActorLocks) -> None:
        self.edits, self.browser, self.views = edits, browser, browser.views
        self.publisher, self.copy = browser.publisher, browser.views.copy

        async def accept(
            context: InputContext, value: RichText | None, update: int, now: datetime
        ) -> Captured[LinkForm]:
            return await edits.capture(context, value, update, now=now)

        self.input = TextFormInput[LinkForm](
            TextFormRuntime(self.publisher, self.copy, edits.inputs, locks, browser.administrator),
            accept,
            self.show,
            InputCopy(
                "information.link.invalid",
                "information.link.use_preview",
                "information.link.unavailable",
            ),
            (LinkEditUnavailable,),
        )

    async def begin(self, action: ResolvedAction) -> None:
        self.browser.require(action.view)
        if action.view.state.route == DIRECTORY and action.name == "add":
            request = LinkRequest.model_validate(
                {"action": "create", "revision": action.params.get("revision")}
            )
        elif action.view.state.route == DETAIL:
            params = DetailParams.model_validate(action.view.state.params)
            request = LinkRequest.model_validate(
                {"action": action.name, "revision": params.revision, "target": params.identifier}
            )
        else:
            raise NavigationUnavailable()
        form = await self.edits.begin(
            action.view, request, update_id(action), now=datetime.now(UTC)
        )
        await self.show(form)

    async def show(self, form: LinkForm) -> None:
        origin, message_id = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.browser.administrator
        )
        await self.browser.show(
            form.actor_id, await self.views.form(form), parent=origin.token, message_id=message_id
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.browser.require(action.view)
        params = LinkFormParams.model_validate(action.view.state.params)
        try:
            if action.name in {"back", "close"}:
                await self._cancel(action, data, message_id, params)
            else:
                return await self._change(action, message_id, params)
        except InformationConflict:
            return await self.copy.text("information.conflict")
        except LinkEditUnavailable, InformationUnavailable, InputUnavailable:
            return await self.copy.text("information.link.unavailable")
        return None

    async def _cancel(
        self, action: ResolvedAction, data: str, message_id: int, params: LinkFormParams
    ) -> None:
        async def cancel() -> None:
            await self.edits.cancel(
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
            self.browser.restore,
            (LinkEditUnavailable, InputUnavailable),
        )

    async def _change(
        self, action: ResolvedAction, message_id: int, params: LinkFormParams
    ) -> str | None:
        actor, now = action.view.actor_id, datetime.now(UTC)
        form = await self.edits.get(params.form_id, actor, now=now)
        if action.name == "save" or form.phase == "saved":
            result = await self.edits.save(
                form.id, actor, params.revision, update_id(action), now=now
            )
            await self.browser.saved(form, result, message_id)
        elif action.name == "edit_again":
            form = await self.edits.input_again(
                form.id, actor, params.revision, update_id(action), now=now
            )
            await self.show(form)
        elif action.name == "review":
            await self.edits.inputs.record_update(actor, update_id(action), now=now)
            if form.phase != "preview":
                return await self.copy.text("information.link.need_input")
            await self.show(form)
        else:
            raise NavigationUnavailable()
        return None

    async def capture(
        self, message: Message, input_context: InputContext, event_update: Update
    ) -> None:
        await self.input.capture(message, input_context, event_update)
