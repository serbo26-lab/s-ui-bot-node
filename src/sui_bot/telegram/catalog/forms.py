"""Catalog metadata prompts and previews use the shared input and presentation lifecycle."""

from contextlib import suppress
from datetime import UTC, datetime

from aiogram.types import Message, Update

from sui_bot.catalog.editing.interaction import CatalogEdits
from sui_bot.catalog.editing.models import EditField, EditForm, EditPhase, EditUnavailable
from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.catalog.controller import CatalogController
from sui_bot.telegram.catalog.form_views import FormViews
from sui_bot.telegram.catalog.params import DIRECTORY, OFFER, FormParams, OfferParams
from sui_bot.telegram.content import send_text
from sui_bot.telegram.incoming import message_text
from sui_bot.telegram.locks import ActorLocks


def update_id(action: ResolvedAction) -> int:
    if action.source_update_id is None:
        raise NavigationUnavailable()
    return action.source_update_id


class CatalogForms:
    def __init__(
        self, edits: CatalogEdits, views: FormViews, browser: CatalogController, locks: ActorLocks
    ) -> None:
        self.edits, self.views, self.browser, self.locks = edits, views, browser, locks
        self.publisher, self.copy = browser.publisher, views.copy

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
        origin = await self.publisher.navigation.origin(
            form.origin_token,
            form.actor_id,
            form.actor_id,
            now=datetime.now(UTC),
            administrator=self.browser.administrator(form.actor_id),
        )
        self.browser.require(origin)
        if origin.message_id is None:
            raise NavigationUnavailable()
        frame = await self.views.build(
            form, FormParams(form_id=form.id, revision=form.revision, text_page=text_page)
        )
        await self.browser.show(
            form.actor_id, frame, parent=origin.token, message_id=origin.message_id
        )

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
        with suppress(EditUnavailable, InputUnavailable):
            await self.edits.cancel(
                params.form_id,
                action.view.actor_id,
                params.revision,
                update_id(action),
                now=datetime.now(UTC),
            )
        if action.name == "close":
            await self.publisher.close(
                data, action.view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
        else:
            origin = await self.publisher.navigation.parent(
                data,
                action.view.actor_id,
                action.view.actor_id,
                message_id,
                now=datetime.now(UTC),
                administrator=True,
            )
            await self.browser.restore(origin, message_id)

    async def _change(self, action: ResolvedAction, message_id: int, params: FormParams) -> None:
        actor = action.view.actor_id
        now = datetime.now(UTC)
        form = await self.edits.get(params.form_id, actor, now=now)
        if action.name == "save":
            key = await self.edits.save(form.id, actor, params.revision, update_id(action), now=now)
            await self.browser.saved(form, key, message_id)
            return
        if form.phase == EditPhase.SAVED:
            if form.result_key is None:
                raise EditUnavailable()
            await self.browser.saved(form, form.result_key, message_id)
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
        actor = private_actor(message)
        if (
            actor is None
            or actor.id != input_context.actor_id
            or not self.browser.administrator(actor.id)
        ):
            return
        async with self.locks.hold(actor.id):
            try:
                await self._capture_value(message, input_context, event_update, actor.id)
            except CatalogUnavailable, EditUnavailable, InputUnavailable, NavigationUnavailable:
                await send_text(
                    self.publisher.bot, actor.id, await self.copy.content.get("catalog.unavailable")
                )

    async def _capture_value(
        self, message: Message, context: InputContext, update: Update, actor_id: int
    ) -> None:
        if not context.awaiting:
            with suppress(InputUnavailable):
                await self.edits.inputs.record_update(
                    actor_id, update.update_id, now=datetime.now(UTC)
                )
            await send_text(
                self.publisher.bot,
                actor_id,
                await self.copy.content.get("catalog.form.use_preview"),
            )
            return
        try:
            value = message_text(message)
        except ValueError:
            value = None
        accepted = await self.edits.capture(context, value, update.update_id, now=datetime.now(UTC))
        if accepted.invalid or accepted.form is None:
            await send_text(
                self.publisher.bot, actor_id, await self.copy.content.get("catalog.form.invalid")
            )
        else:
            await self.show(accepted.form)
