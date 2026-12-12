"""Durable owner-bound edit sessions; callers remain responsible for authorization."""

from datetime import datetime

from sui_bot.content.models import RichText
from sui_bot.faq.editing import inputs, saving, start
from sui_bot.faq.editing.models import EditDraft, EditField, EditKind, EditPhase, SaveReceipt
from sui_bot.faq.editing.store import expect, find, positive_id
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp


class FaqEdits:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def begin(
        self,
        actor_id: int,
        kind: EditKind,
        *,
        entry_id: int = 0,
        selected: EditField = EditField.BODY,
        after_message_id: int = 0,
        origin_token: str | None = None,
        expected_revision: int,
        now: datetime,
    ) -> EditDraft:
        async with self.database.transaction() as connection:
            return await start.begin(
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

    async def get(self, draft_id: str, actor_id: int, *, now: datetime) -> EditDraft:
        async with self.database.connect() as connection:
            return await find(connection, draft_id, actor_id, to_timestamp(now))

    async def active(self, actor_id: int, *, now: datetime) -> EditDraft | None:
        async with self.database.connect() as connection:
            return await inputs.active(connection, actor_id, to_timestamp(now))

    async def capture(
        self, actor_id: int, message_id: int, value: RichText, *, now: datetime
    ) -> EditDraft | None:
        async with self.database.transaction() as connection:
            return await inputs.capture(connection, actor_id, message_id, value, to_timestamp(now))

    async def request_input(
        self,
        draft_id: str,
        actor_id: int,
        expected_revision: int,
        selected: EditField,
        *,
        after_message_id: int,
        now: datetime,
    ) -> EditDraft:
        timestamp = to_timestamp(now)
        async with self.database.transaction() as connection:
            draft = await find(connection, draft_id, actor_id, timestamp)
            return await inputs.request_input(
                connection, draft, expected_revision, selected, after_message_id, timestamp
            )

    async def empty_body(
        self, draft_id: str, actor_id: int, expected_revision: int, *, now: datetime
    ) -> EditDraft:
        timestamp = to_timestamp(now)
        async with self.database.transaction() as connection:
            draft = await find(connection, draft_id, actor_id, timestamp)
            return await inputs.empty_body(connection, draft, expected_revision, timestamp)

    async def cancel_actor(self, actor_id: int) -> None:
        positive_id(actor_id)
        async with self.database.transaction() as connection:
            await connection.execute(
                "UPDATE faq_edit_drafts SET phase='cancelled',input_field=NULL,revision=revision+1 "
                "WHERE actor_id=? AND phase IN ('input','preview')",
                (actor_id,),
            )

    async def cancel(
        self, draft_id: str, actor_id: int, expected_revision: int, *, now: datetime
    ) -> None:
        async with self.database.transaction() as connection:
            draft = await find(connection, draft_id, actor_id, to_timestamp(now))
            expect(draft, expected_revision, EditPhase.INPUT, EditPhase.PREVIEW)
            await connection.execute(
                "UPDATE faq_edit_drafts SET phase='cancelled',input_field=NULL,revision=revision+1 "
                "WHERE id=?",
                (draft_id,),
            )

    async def save(
        self, draft_id: str, actor_id: int, expected_revision: int, *, now: datetime
    ) -> SaveReceipt:
        timestamp = to_timestamp(now)
        async with self.database.transaction() as connection:
            draft = await find(connection, draft_id, actor_id, timestamp)
            return await saving.save(connection, draft, expected_revision, timestamp)
