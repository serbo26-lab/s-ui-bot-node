"""Administrative use cases; all writes use published or draft revision guards."""

from contextlib import suppress
from datetime import UTC, datetime

from aiogram.types import Message, Update

from sui_bot.content.models import Entity, RichText
from sui_bot.faq.editing.interaction import FaqInputs
from sui_bot.faq.editing.models import DraftUnavailable, EditDraft, EditField, EditKind
from sui_bot.faq.models import FaqConflict, FaqInvalid, FaqUnavailable
from sui_bot.interaction.models import InputContext, InputUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.content import send_text
from sui_bot.telegram.faq.editing.draft_views import DraftViews
from sui_bot.telegram.faq.editing.params import DRAFT, HOME, DraftParams, ManageParams
from sui_bot.telegram.faq.editing.screens import AdminFaqScreens
from sui_bot.telegram.locks import ActorLocks


class AdminFaqController:
    def __init__(
        self, screens: AdminFaqScreens, drafts: DraftViews, edits: FaqInputs, locks: ActorLocks
    ) -> None:
        self.screens, self.drafts, self.edits, self.locks = screens, drafts, edits, locks
        self.views, self.publisher = screens.views, screens.publisher
        self.administrator = screens.administrator

    async def open_message(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is None or not self.administrator(actor.id):
            return
        async with self.locks.hold(actor.id):
            await self.screens.show(actor.id, await self.views.home())

    async def _origin(self, draft: EditDraft) -> View:
        if draft.origin_token is None:
            raise NavigationUnavailable()
        return await self.screens.origin(draft.origin_token, draft.actor_id)

    async def _draft(self, draft: EditDraft, *, text_page: int = 0) -> None:
        origin = await self._origin(draft)
        if origin.message_id is None:
            raise NavigationUnavailable()
        screen = await self.drafts.build(
            draft, DraftParams(draft_id=draft.id, revision=draft.revision, text_page=text_page)
        )
        await self.screens.show(
            draft.actor_id, screen, parent=draft.origin_token, message_id=origin.message_id
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        if not self.administrator(action.view.actor_id):
            raise NavigationUnavailable()
        try:
            if action.view.state.route == DRAFT:
                await self._edit_action(action, data, message_id)
            else:
                await self._manage_action(action, data, message_id)
        except FaqConflict:
            key = "faq.edit.conflict" if action.view.state.route == DRAFT else "faq.manage.conflict"
            return await self.views.label(key)
        except DraftUnavailable, FaqUnavailable, FaqInvalid, InputUnavailable:
            return await self.views.label("faq.edit.unavailable")
        return None

    async def _manage_action(self, action: ResolvedAction, data: str, message_id: int) -> None:
        view, name = action.view, action.name
        if await self.screens.navigate(action, data, message_id):
            return
        if view.state.route == HOME and name == "faq":
            screen = await self.views.build(ManageParams(), back=True)
            await self.screens.show(view.actor_id, screen, parent=view.token, message_id=message_id)
            return
        params = ManageParams.model_validate(view.state.params)
        if name == "settings":
            await self.screens.show(
                view.actor_id,
                await self.screens.tree.settings(params.entry_id),
                parent=view.token,
                message_id=message_id,
            )
            return
        if name in {"title", "body", "url", "add_page", "add_link"}:
            await self._begin(action, params)
            return
        parent: str | None
        if name.startswith("open_"):
            selected = ManageParams.model_validate(action.params)
            screen = await self.views.build(selected, back=True)
            parent = view.token
        elif name in {"previous", "next", "refresh"}:
            selected = ManageParams.model_validate({**params.model_dump(), **action.params})
            screen = await self.views.build(selected, back=view.parent_token is not None)
            parent = view.parent_token
        else:
            raise NavigationUnavailable()
        await self.screens.show(view.actor_id, screen, parent=parent, message_id=message_id)

    async def _begin(self, action: ResolvedAction, params: ManageParams) -> None:
        kind = EditKind.ROOT if params.entry_id == 0 else EditKind.UPDATE
        if action.name.startswith("add_"):
            kind = EditKind.CREATE_PAGE if action.name == "add_page" else EditKind.CREATE_LINK
            selected = EditField.TITLE
        else:
            selected = EditField(action.name)
        draft = await self.edits.begin(
            action.view.actor_id,
            kind,
            entry_id=params.entry_id,
            selected=selected,
            after_message_id=action.view.message_id or 0,
            origin_token=action.view.token,
            expected_revision=params.revision,
            update_id=self._source(action),
            now=datetime.now(UTC),
        )
        await self._draft(draft)

    async def _edit_action(self, action: ResolvedAction, data: str, message_id: int) -> None:
        params = DraftParams.model_validate(action.view.state.params)
        actor_id, name = action.view.actor_id, action.name
        now = datetime.now(UTC)
        if name == "close":
            with suppress(DraftUnavailable, InputUnavailable):
                await self.edits.cancel(
                    params.draft_id,
                    actor_id,
                    params.revision,
                    update_id=self._source(action),
                    now=now,
                )
            await self.publisher.close(data, actor_id, message_id, now=now, administrator=True)
            return
        draft = await self.edits.get(params.draft_id, actor_id, now=now)
        if name == "back":
            await self.edits.cancel(
                draft.id, actor_id, params.revision, update_id=self._source(action), now=now
            )
            await self.screens.restore(await self._origin(draft), message_id)
        elif name == "save":
            receipt = await self.edits.save(
                draft.id, actor_id, params.revision, update_id=self._source(action), now=now
            )
            origin = await self._origin(draft)
            if draft.kind in {EditKind.CREATE_PAGE, EditKind.CREATE_LINK}:
                screen = await self.views.build(ManageParams(entry_id=receipt.entry_id), back=True)
                await self.screens.show(
                    actor_id, screen, parent=origin.token, message_id=message_id
                )
            else:
                await self.screens.restore(origin, message_id)
        else:
            await self._change_draft(action, draft, params)

    async def _change_draft(
        self, action: ResolvedAction, draft: EditDraft, params: DraftParams
    ) -> None:
        actor_id, name, now = draft.actor_id, action.name, datetime.now(UTC)
        if name in {"title", "body", "url"}:
            draft = await self.edits.request_input(
                draft.id,
                actor_id,
                params.revision,
                EditField(name),
                after_message_id=action.view.message_id or 0,
                update_id=self._source(action),
                now=now,
            )
        elif name == "empty":
            draft = await self.edits.empty_body(
                draft.id, actor_id, params.revision, update_id=self._source(action), now=now
            )
        elif name in {"previous", "next"}:
            if draft.revision != params.revision:
                raise DraftUnavailable()
            selected = DraftParams.model_validate({**params.model_dump(), **action.params})
            await self._draft(draft, text_page=selected.text_page)
            return
        else:
            raise NavigationUnavailable()
        await self._draft(draft)

    @staticmethod
    def _source(action: ResolvedAction) -> int:
        if action.source_update_id is None:
            raise NavigationUnavailable()
        return action.source_update_id

    @staticmethod
    def _text(message: Message) -> RichText:
        if message.text is None:
            raise ValueError("A text message must answer the current prompt")
        return RichText(
            message.text,
            tuple(
                Entity.from_dict(entity.model_dump(mode="json", exclude_none=True))
                for entity in message.entities or ()
            ),
        )

    async def capture(
        self, message: Message, input_context: InputContext, event_update: Update
    ) -> None:
        actor = private_actor(message)
        if actor is None or actor.id != input_context.actor_id or not self.administrator(actor.id):
            return
        async with self.locks.hold(actor.id):
            try:
                result = await self.edits.capture(
                    input_context,
                    event_update.update_id,
                    message.message_id,
                    lambda: self._text(message),
                    now=datetime.now(UTC),
                )
                if result.invalid:
                    await send_text(
                        self.publisher.bot,
                        actor.id,
                        await self.views.content.get("faq.edit.input_invalid"),
                    )
                elif result.draft is not None:
                    await self._draft(result.draft)
            except InputUnavailable:
                return
            except DraftUnavailable, NavigationUnavailable:
                await send_text(
                    self.publisher.bot,
                    actor.id,
                    await self.views.content.get("faq.edit.unavailable"),
                )
