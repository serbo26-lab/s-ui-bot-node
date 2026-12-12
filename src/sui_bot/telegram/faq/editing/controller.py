"""Administrative use cases; all writes use published or draft revision guards."""

from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime

from aiogram.types import Message

from sui_bot.content.models import Entity, RichText
from sui_bot.faq.editing.models import DraftUnavailable, EditDraft, EditField, EditKind, EditPhase
from sui_bot.faq.editing.repository import FaqEdits
from sui_bot.faq.models import FaqConflict, FaqInvalid, FaqUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.content import send_text
from sui_bot.telegram.faq.editing.draft_views import DraftViews
from sui_bot.telegram.faq.editing.params import DRAFT, HOME, MANAGE, DraftParams, ManageParams
from sui_bot.telegram.faq.editing.views import ManagementViews
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import Screen, ScreenPublisher


class AdminFaqController:
    def __init__(
        self,
        views: ManagementViews,
        drafts: DraftViews,
        edits: FaqEdits,
        publisher: ScreenPublisher,
        locks: ActorLocks,
        administrator: Callable[[int], bool],
    ) -> None:
        self.views, self.drafts, self.edits = views, drafts, edits
        self.publisher, self.locks, self.administrator = publisher, locks, administrator

    async def open_message(self, message: Message) -> None:
        actor = message.from_user
        if (
            actor is None
            or not self.administrator(actor.id)
            or message.chat.type != "private"
            or message.chat.id != actor.id
        ):
            return
        async with self.locks.hold(actor.id):
            await self.edits.cancel_actor(actor.id)
            await self._publish(actor.id, await self.views.home())

    async def _publish(
        self,
        actor_id: int,
        screen: Screen,
        *,
        parent: str | None = None,
        message_id: int | None = None,
    ) -> None:
        await self.publisher.show(
            actor_id,
            screen,
            now=datetime.now(UTC),
            parent_token=parent,
            message_id=message_id,
            requires_admin=True,
            administrator=self.administrator(actor_id),
        )

    async def _restore(self, origin: View, message_id: int) -> None:
        if origin.state.route == HOME:
            screen = await self.views.home()
        elif origin.state.route == MANAGE:
            params = ManageParams.model_validate(origin.state.params)
            screen = await self.views.build(params, back=origin.parent_token is not None)
        else:
            raise NavigationUnavailable()
        await self._publish(
            origin.actor_id, screen, parent=origin.parent_token, message_id=message_id
        )

    async def _origin(self, draft: EditDraft) -> View:
        if draft.origin_token is None:
            raise NavigationUnavailable()
        return await self.publisher.navigation.origin(
            draft.origin_token,
            draft.actor_id,
            draft.actor_id,
            now=datetime.now(UTC),
            administrator=self.administrator(draft.actor_id),
        )

    async def _draft(self, draft: EditDraft, *, text_page: int = 0) -> None:
        origin = await self._origin(draft)
        if origin.message_id is None:
            raise NavigationUnavailable()
        screen = await self.drafts.build(
            draft, DraftParams(draft_id=draft.id, revision=draft.revision, text_page=text_page)
        )
        await self._publish(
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
            return await self.views.label("faq.edit.conflict")
        except DraftUnavailable, FaqUnavailable, FaqInvalid:
            return await self.views.label("faq.edit.unavailable")
        return None

    async def _manage_action(self, action: ResolvedAction, data: str, message_id: int) -> None:
        view, name = action.view, action.name
        if name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=True
            )
            return
        if name == "back":
            origin = await self.publisher.navigation.parent(
                data,
                view.actor_id,
                view.actor_id,
                message_id,
                now=datetime.now(UTC),
                administrator=True,
            )
            await self._restore(origin, message_id)
            return
        if view.state.route == HOME and name == "faq":
            screen = await self.views.build(ManageParams(), back=True)
            await self._publish(view.actor_id, screen, parent=view.token, message_id=message_id)
            return
        params = ManageParams.model_validate(view.state.params)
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
        await self._publish(view.actor_id, screen, parent=parent, message_id=message_id)

    async def _begin(self, action: ResolvedAction, params: ManageParams) -> None:
        kind = EditKind.ROOT if params.entry_id == 0 else EditKind.UPDATE
        selected = EditField.BODY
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
            now=datetime.now(UTC),
        )
        await self._draft(draft)

    async def _edit_action(self, action: ResolvedAction, data: str, message_id: int) -> None:
        params = DraftParams.model_validate(action.view.state.params)
        actor_id, name = action.view.actor_id, action.name
        now = datetime.now(UTC)
        if name == "close":
            with suppress(DraftUnavailable):
                await self.edits.cancel(params.draft_id, actor_id, params.revision, now=now)
            await self.publisher.close(data, actor_id, message_id, now=now, administrator=True)
            return
        draft = await self.edits.get(params.draft_id, actor_id, now=now)
        if name == "back":
            await self.edits.cancel(draft.id, actor_id, params.revision, now=now)
            await self._restore(await self._origin(draft), message_id)
        elif name == "save":
            receipt = await self.edits.save(draft.id, actor_id, params.revision, now=now)
            origin = await self._origin(draft)
            if draft.kind in {EditKind.CREATE_PAGE, EditKind.CREATE_LINK}:
                screen = await self.views.build(ManageParams(entry_id=receipt.entry_id), back=True)
                await self._publish(actor_id, screen, parent=origin.token, message_id=message_id)
            else:
                await self._restore(origin, message_id)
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
                now=now,
            )
        elif name == "empty":
            draft = await self.edits.empty_body(draft.id, actor_id, params.revision, now=now)
        elif name in {"previous", "next"}:
            if draft.revision != params.revision:
                raise DraftUnavailable()
            selected = DraftParams.model_validate({**params.model_dump(), **action.params})
            await self._draft(draft, text_page=selected.text_page)
            return
        else:
            raise NavigationUnavailable()
        await self._draft(draft)

    async def capture(self, message: Message) -> None:
        actor = message.from_user
        if (
            actor is None
            or not self.administrator(actor.id)
            or message.chat.type != "private"
            or message.chat.id != actor.id
        ):
            return
        async with self.locks.hold(actor.id):
            try:
                active = await self.edits.active(actor.id, now=datetime.now(UTC))
                if active is None:
                    return
                if message.text is None or active.phase != EditPhase.INPUT:
                    raise ValueError("A text message must answer the current prompt")
                value = RichText(
                    message.text,
                    tuple(
                        Entity.from_dict(entity.model_dump(mode="json", exclude_none=True))
                        for entity in message.entities or ()
                    ),
                )
                draft = await self.edits.capture(
                    actor.id, message.message_id, value, now=datetime.now(UTC)
                )
                if draft is not None:
                    await self._draft(draft)
            except ValueError:
                await send_text(
                    self.publisher.bot,
                    actor.id,
                    await self.views.content.get("faq.edit.input_invalid"),
                )
            except DraftUnavailable, NavigationUnavailable:
                await send_text(
                    self.publisher.bot,
                    actor.id,
                    await self.views.content.get("faq.edit.unavailable"),
                )
