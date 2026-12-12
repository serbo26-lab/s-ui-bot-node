"""FAQ domain edits and shared input ownership use one local transaction."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

import aiosqlite

from sui_bot.content.models import RichText
from sui_bot.faq.editing import inputs, saving, start
from sui_bot.faq.editing.models import (
    DraftUnavailable,
    EditDraft,
    EditField,
    EditKind,
    EditPhase,
    SaveReceipt,
)
from sui_bot.faq.editing.repository import FaqEdits
from sui_bot.faq.editing.store import cancel_active, expect, find
from sui_bot.interaction.models import Change, InputContext, InputUnavailable, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage.timestamps import to_timestamp

FEATURE = "faq.edit"


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await cancel_active(connection, context.reference, context.actor_id)


@dataclass(frozen=True)
class Capture:
    draft: EditDraft | None
    invalid: bool = False


class FaqInputs:
    def __init__(self, coordinator: InputCoordinator) -> None:
        self.coordinator = coordinator
        self.edits = FaqEdits(coordinator.database)

    async def get(self, draft_id: str, actor_id: int, *, now: datetime) -> EditDraft:
        await self._context(draft_id, actor_id, now)
        return await self.edits.get(draft_id, actor_id, now=now)

    async def _context(self, draft_id: str, actor_id: int, now: datetime) -> InputContext:
        context = await self.coordinator.current(actor_id, now=now)
        if context is None or context.feature != FEATURE or context.reference != draft_id:
            raise DraftUnavailable()
        return context

    async def begin(
        self,
        actor_id: int,
        kind: EditKind,
        *,
        entry_id: int,
        selected: EditField,
        after_message_id: int,
        origin_token: str,
        expected_revision: int,
        update_id: int,
        now: datetime,
    ) -> EditDraft:
        async def build(connection: aiosqlite.Connection) -> Target[EditDraft]:
            draft = await start.begin(
                connection,
                actor_id,
                kind,
                entry_id=entry_id,
                selected=selected,
                after_message_id=after_message_id,
                origin_token=origin_token,
                expected_revision=expected_revision,
                now=now,
            )
            return Target(draft.id, True, draft.expires_at, draft)

        _, draft = await self.coordinator.begin(actor_id, FEATURE, update_id, build, now=now)
        return draft

    async def _change[T](
        self,
        draft_id: str,
        actor_id: int,
        expected_revision: int,
        update_id: int,
        operation: Callable[[aiosqlite.Connection, EditDraft, int], Awaitable[Change[T]]],
        now: datetime,
    ) -> T:
        context = await self._context(draft_id, actor_id, now)

        async def apply(connection: aiosqlite.Connection, current: InputContext) -> Change[T]:
            draft = await find(connection, current.reference, current.actor_id, to_timestamp(now))
            expect(draft, expected_revision, EditPhase.INPUT, EditPhase.PREVIEW)
            return await operation(connection, draft, to_timestamp(now))

        return await self.coordinator.change(context, update_id, apply, now=now)

    async def request_input(
        self,
        draft_id: str,
        actor_id: int,
        expected_revision: int,
        selected: EditField,
        *,
        after_message_id: int,
        update_id: int,
        now: datetime,
    ) -> EditDraft:
        async def request(
            connection: aiosqlite.Connection, draft: EditDraft, timestamp: int
        ) -> Change[EditDraft]:
            changed = await inputs.request_input(
                connection, draft, expected_revision, selected, after_message_id, timestamp
            )
            return Change(changed, True)

        return await self._change(draft_id, actor_id, expected_revision, update_id, request, now)

    async def empty_body(
        self, draft_id: str, actor_id: int, expected_revision: int, *, update_id: int, now: datetime
    ) -> EditDraft:
        async def empty(
            connection: aiosqlite.Connection, draft: EditDraft, timestamp: int
        ) -> Change[EditDraft]:
            changed = await inputs.empty_body(connection, draft, expected_revision, timestamp)
            return Change(changed, False)

        return await self._change(draft_id, actor_id, expected_revision, update_id, empty, now)

    async def save(
        self, draft_id: str, actor_id: int, expected_revision: int, *, update_id: int, now: datetime
    ) -> SaveReceipt:
        async def publish(
            connection: aiosqlite.Connection, draft: EditDraft, timestamp: int
        ) -> Change[SaveReceipt]:
            receipt = await saving.save(connection, draft, expected_revision, timestamp)
            return Change(receipt, None)

        return await self._change(draft_id, actor_id, expected_revision, update_id, publish, now)

    async def cancel(
        self, draft_id: str, actor_id: int, expected_revision: int, *, update_id: int, now: datetime
    ) -> None:
        async def discard(
            connection: aiosqlite.Connection, draft: EditDraft, timestamp: int
        ) -> Change[None]:
            await cancel_active(connection, draft.id, draft.actor_id)
            return Change(None, None)

        await self._change(draft_id, actor_id, expected_revision, update_id, discard, now)

    async def capture(
        self,
        context: InputContext,
        update_id: int,
        message_id: int,
        read: Callable[[], RichText],
        *,
        now: datetime,
    ) -> Capture:
        async def apply(connection: aiosqlite.Connection, current: InputContext) -> Change[Capture]:
            if current.feature != FEATURE:
                raise InputUnavailable()
            draft = await find(connection, current.reference, current.actor_id, to_timestamp(now))
            if draft.phase != EditPhase.INPUT:
                raise DraftUnavailable()
            try:
                changed = await inputs.capture(
                    connection, current.actor_id, message_id, read(), to_timestamp(now)
                )
            except ValueError:
                # Invalid input still advances ordering, without changing the domain draft.
                return Change(Capture(None, invalid=True), True)
            return Change(Capture(changed), changed is None)

        return await self.coordinator.change(context, update_id, apply, now=now, require_input=True)
