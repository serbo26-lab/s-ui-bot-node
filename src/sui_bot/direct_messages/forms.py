"""Recipient, draft and one-shot confirmation share the existing input transactions."""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.content.models import RichText
from sui_bot.direct_messages import capture, store
from sui_bot.direct_messages.models import (
    Capture,
    DirectMessageUnavailable,
    Form,
    Problem,
    Recipient,
)
from sui_bot.direct_messages.recipients import Recipients
from sui_bot.interaction.forms import FormSessions
from sui_bot.interaction.models import Change, InputContext, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.timestamps import to_timestamp

Queue = Callable[[aiosqlite.Connection, Form, datetime], Awaitable[str]]


class DirectMessages:
    def __init__(self, inputs: InputCoordinator, recipients: Recipients, queue: Queue) -> None:
        self.inputs, self.recipients, self.queue = inputs, recipients, queue
        self.sessions = FormSessions(
            inputs,
            store.FEATURE,
            store.find,
            DirectMessageUnavailable,
            frozenset({"recipient", "choose", "body", "preview"}),
        )

    async def get(self, form_id: str, actor_id: int, *, now: datetime) -> Form:
        return await self.sessions.get(form_id, actor_id, now=now)

    async def begin(
        self, origin: View, update_id: int, *, now: datetime, recipient: Recipient | None = None
    ) -> Form:
        if not origin.requires_admin:
            raise NavigationUnavailable()
        form_id, expires = uuid4().hex, min(now + timedelta(hours=1), origin.expires_at)

        async def create(connection: aiosqlite.Connection) -> Target[Form]:
            await require_current(connection, origin, now=now)
            await connection.execute(
                "INSERT INTO direct_message_forms(id,actor_id,origin_token,expires_at) "
                "VALUES(?,?,?,?)",
                (form_id, origin.actor_id, origin.token, to_timestamp(expires)),
            )
            if recipient:
                await store.select_recipient(connection, form_id, recipient)
            form = await store.find(connection, form_id, origin.actor_id, to_timestamp(now))
            return Target(form_id, True, expires, form)

        _, form = await self.inputs.begin(
            origin.actor_id, store.FEATURE, update_id, create, now=now
        )
        return form

    async def capture(
        self, context: InputContext, value: RichText | None, update_id: int, *, now: datetime
    ) -> Capture:
        if context.feature != store.FEATURE:
            raise DirectMessageUnavailable()
        before = await self.get(context.reference, context.actor_id, now=now)
        result: Recipient | str | None = None
        problem: Problem | None = None
        if before.phase == "recipient":
            try:
                if value is None:
                    raise ValueError("A recipient requires text")
                result = await self.recipients.lookup(value.text)
            except ValueError:
                problem = "query_invalid"
            if result == "":
                problem = "recipient_missing"

        async def accept(
            connection: aiosqlite.Connection, current: InputContext
        ) -> Change[Capture]:
            form = await store.find(
                connection, current.reference, current.actor_id, to_timestamp(now)
            )
            if form.phase != before.phase or form.revision != before.revision:
                raise DirectMessageUnavailable()
            if form.phase == "recipient":
                return await capture.recipient(connection, form, result, problem, to_timestamp(now))
            if form.phase == "body":
                return await capture.body(connection, form, value, to_timestamp(now))
            raise DirectMessageUnavailable()

        return await self.inputs.change(context, update_id, accept, now=now, require_input=True)

    async def choose(
        self,
        form_id: str,
        actor_id: int,
        revision: int,
        update_id: int,
        telegram_id: int,
        *,
        now: datetime,
    ) -> Form:
        before = await self.get(form_id, actor_id, now=now)
        if before.phase != "choose" or before.query is None:
            raise DirectMessageUnavailable()
        try:
            recipient = await self.recipients.choose(before.query, telegram_id)
        except ValueError:
            raise DirectMessageUnavailable() from None

        async def select(connection: aiosqlite.Connection, form: Form) -> Change[Form]:
            if form.phase != "choose" or form.query != before.query:
                raise DirectMessageUnavailable()
            await store.select_recipient(connection, form.id, recipient)
            return Change(await store.find(connection, form.id, actor_id, to_timestamp(now)), True)

        return await self.sessions.change(form_id, actor_id, revision, update_id, select, now)

    async def input_again(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> Form:
        async def edit(connection: aiosqlite.Connection, form: Form) -> Change[Form]:
            if form.phase != "preview":
                raise DirectMessageUnavailable()
            await connection.execute(
                "UPDATE direct_message_forms SET phase='body',revision=revision+1 WHERE id=?",
                (form.id,),
            )
            return Change(await store.find(connection, form.id, actor_id, to_timestamp(now)), True)

        return await self.sessions.change(form_id, actor_id, revision, update_id, edit, now)

    async def confirm(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> str:
        async def commit(connection: aiosqlite.Connection, form: Form) -> str:
            if form.phase != "preview" or form.recipient is None or not form.body.text:
                raise DirectMessageUnavailable()
            job_id = await self.queue(connection, form, now)
            await connection.execute(
                "UPDATE direct_message_forms SET phase='saved',saved_from_revision=revision,"
                "revision=revision+1,delivery_job=? WHERE id=?",
                (job_id, form.id),
            )
            return job_id

        return await self.sessions.save(form_id, actor_id, revision, update_id, commit, now=now)

    async def cancel(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> None:
        async def discard(connection: aiosqlite.Connection, form: Form) -> None:
            await connection.execute(
                "UPDATE direct_message_forms SET phase='cancelled',revision=revision+1 WHERE id=?",
                (form.id,),
            )

        await self.sessions.cancel(form_id, actor_id, revision, update_id, discard, now=now)
