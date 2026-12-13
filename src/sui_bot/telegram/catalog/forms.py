"""Catalog metadata prompts and previews use the shared input and presentation lifecycle."""

from datetime import UTC, datetime

from aiogram.types import Message, Update

from sui_bot.catalog.editing.interaction import CatalogEdits
from sui_bot.catalog.editing.models import EditField, EditForm, EditPhase, EditUnavailable
from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable
from sui_bot.content.models import RichText
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.catalog.controller import CatalogController
from sui_bot.telegram.catalog.form_views import FormViews
from sui_bot.telegram.catalog.params import DIRECTORY, OFFER, FormParams, OfferParams
from sui_bot.telegram.form_input import Captured, InputCopy, TextFormInput, TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, leave_form
from sui_bot.telegram.locks import ActorLocks


def update_id(action: ResolvedAction) -> int:
    if action.source_update_id is None:
        raise NavigationUnavailable()
    return action.source_update_id


class CatalogForms:
    def __init__(
        self, edits: CatalogEdits, views: FormViews, browser: CatalogController, locks: ActorLocks
    ) -> None:
        self.edits, self.views, self.browser = edits, views, browser
        self.publisher, self.copy = browser.publisher, views.copy

        async def accept(
            context: InputContext, value: RichText | None, update: int, now: datetime
        ) -> Captured[EditForm]:
            return await edits.capture(context, value, update, now=now)

        self.input = TextFormInput[EditForm](
            TextFormRuntime(self.publisher, self.copy, edits.inputs, locks, browser.administrator),
            accept,
            self.show,
            InputCopy("catalog.form.invalid", "catalog.form.use_preview", "catalog.unavailable"),
            (CatalogUnavailable, EditUnavailable),
        )

    async def begin(self, action: ResolvedAction) -> None:
        self.browser.require(action.view)
        selected = EditField(action.name)
        key, revision = None, None
        if selected == EditField.NEW:
            if action.view.state.route != DIRECTORY:
                raise NavigationUnavailable()
        else:
            if action.view.state.route != OFFER:
                raise NavigationUnavailable()
            params = OfferParams.model_validate(action.view.state.params)
            key, revision = params.key, params.revision
        form = await self.edits.begin(
            action.view,
            selected,
            update_id(action),
            offer_key=key,
            expected_revision=revision,
            now=datetime.now(UTC),
        )
        await self.show(form)

    async def show(self, form: EditForm, *, text_page: int = 0) -> None:
        origin, message_id = await administrative_origin(
            self.publisher, form.actor_id, form.origin_token, self.browser.administrator
        )
        frame = await self.views.build(
            form, FormParams(form_id=form.id, revision=form.revision, text_page=text_page)
        )
        await self.browser.show(form.actor_id, frame, parent=origin.token, message_id=message_id)

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.browser.require(action.view)
        params = FormParams.model_validate(action.view.state.params)
        try:
            if action.name in {"back", "close"}:
                await self._cancel(action, data, message_id, params)
            else:
                await self._change(action, message_id, params)
        except CatalogConflict:
            return await self.copy.text("catalog.edit.conflict")
        except CatalogUnavailable, EditUnavailable, InputUnavailable:
            return await self.copy.text("catalog.unavailable")
        return None

    async def _cancel(
        self, action: ResolvedAction, data: str, message_id: int, params: FormParams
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
            (EditUnavailable, InputUnavailable),
        )

    async def _change(self, action: ResolvedAction, message_id: int, params: FormParams) -> None:
        actor = action.view.actor_id
        now = datetime.now(UTC)
        form = await self.edits.get(params.form_id, actor, now=now)
        if action.name == "save" or form.phase == EditPhase.SAVED:
            key = await self.edits.save(form.id, actor, params.revision, update_id(action), now=now)
            await self.browser.saved(form, key, message_id)
            return
        if action.name == "edit_again":
            form = await self.edits.input_again(
                form.id, actor, params.revision, update_id(action), now=now
            )
        elif action.name == "empty":
            form = await self.edits.empty(
                form.id, actor, params.revision, update_id(action), now=now
            )
        elif action.name not in {"text_previous", "text_next"}:
            raise NavigationUnavailable()
        selected = FormParams.model_validate({**params.model_dump(), **action.params})
        await self.show(form, text_page=selected.text_page)

    async def capture(
        self, message: Message, input_context: InputContext, event_update: Update
    ) -> None:
        await self.input.capture(message, input_context, event_update)
