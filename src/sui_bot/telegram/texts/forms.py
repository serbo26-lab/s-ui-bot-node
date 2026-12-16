"""SQL text input reuses capture, ordering, native rendering and contextual form exits."""

from datetime import UTC, datetime

from aiogram.types import Message, Update

from sui_bot.content.editing.interaction import TextEdits
from sui_bot.content.editing.models import TextEditUnavailable, TextForm
from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentConflict
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.form_input import Captured, InputCopy, TextFormInput, TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, leave_form, update_id
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.templates import PreviewUnavailable
from sui_bot.telegram.texts.controller import TextController
from sui_bot.telegram.texts.form_views import TextFormViews
from sui_bot.telegram.texts.params import SLOT, SlotParams, TextFormParams


class TextForms:
    def __init__(
        self, edits: TextEdits, views: TextFormViews, browser: TextController, locks: ActorLocks
    ) -> None:
        self.edits, self.views, self.browser = edits, views, browser
        self.publisher, self.copy = browser.publisher, views.copy

        async def accept(
            context: InputContext, value: RichText | None, update: int, now: datetime
        ) -> Captured[TextForm]:
            if value is not None:
                form = await edits.get(context.reference, context.actor_id, now=now)
                try:
                    await self.views.views.render(value, form.content_key)
                except ValueError:
                    value = None
                except PreviewUnavailable:
                    pass
            return await edits.capture(context, value, update, now=now)

        async def invalid_key(context: InputContext) -> str:
            form = await edits.get(context.reference, context.actor_id, now=datetime.now(UTC))
            return self.views.views.slot_key("texts.invalid.input", form.content_key)

        self.input = TextFormInput[TextForm](
            TextFormRuntime(self.publisher, self.copy, edits.inputs, locks, browser.administrator),
            accept,
            self.show,
            InputCopy("texts.invalid.input", "texts.use_preview.input", "texts.unavailable"),
            (TextEditUnavailable,),
            invalid_key=invalid_key,
        )

    async def begin(self, action: ResolvedAction) -> None:
        self.browser.require(action.view)
        if action.view.state.route != SLOT or action.name != "edit":
            raise NavigationUnavailable()
        params = SlotParams.model_validate(action.view.state.params)
        form = await self.edits.begin(
            action.view,
            params.key,
            update_id(action),
            expected_revision=params.revision,
            now=datetime.now(UTC),
        )
        await self.show(form)

    async def show(self, form: TextForm, *, text_page: int = 0, raw: bool = False) -> None:
        origin, message_id = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.browser.administrator
        )
        frame = await self.views.build(
            form,
            TextFormParams(
                form_id=form.id,
                revision=form.revision,
                text_page=text_page,
                raw=raw,
            ),
        )
        await self.browser.show(form.actor_id, frame, parent=origin.token, message_id=message_id)

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.browser.require(action.view)
        params = TextFormParams.model_validate(action.view.state.params)
        try:
            if action.name in {"back", "close"}:
                await self._cancel(action, data, message_id, params)
            else:
                return await self._change(action, message_id, params)
        except ContentConflict:
            return await self.copy.text("texts.conflict")
        except TextEditUnavailable, InputUnavailable, KeyError:
            return await self.copy.text("texts.unavailable")
        return None

    async def _cancel(
        self, action: ResolvedAction, data: str, message_id: int, params: TextFormParams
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
            (TextEditUnavailable, InputUnavailable),
        )

    async def _change(
        self, action: ResolvedAction, message_id: int, params: TextFormParams
    ) -> str | None:
        actor, now = action.view.actor_id, datetime.now(UTC)
        form = await self.edits.get(params.form_id, actor, now=now)
        if action.name == "save" or form.phase == "saved":
            key = await self.edits.save(form.id, actor, params.revision, update_id(action), now=now)
            await self.browser.saved(form, key, message_id)
            return None
        if action.name == "edit_again":
            form = await self.edits.input_again(
                form.id, actor, params.revision, update_id(action), now=now
            )
        elif action.name == "empty":
            form = await self.edits.empty(
                form.id, actor, params.revision, update_id(action), now=now
            )
        elif action.name in {"review", "text_previous", "text_next", "template", "result"}:
            await self.edits.inputs.record_update(actor, update_id(action), now=now)
            if form.phase == "input":
                return await self.copy.text("texts.need_input")
        else:
            raise NavigationUnavailable()
        selected = TextFormParams.model_validate({**params.model_dump(), **action.params})
        await self.show(form, text_page=selected.text_page, raw=selected.raw)
        return None

    async def capture(
        self, message: Message, input_context: InputContext, event_update: Update
    ) -> None:
        await self.input.capture(message, input_context, event_update)
