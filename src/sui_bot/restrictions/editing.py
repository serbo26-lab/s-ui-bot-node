"""Confirmation, event receipt and completion of shared input commit together."""

from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.interaction.forms import FormSessions
from sui_bot.interaction.models import Change, InputContext, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.restrictions import form_store, store
from sui_bot.restrictions.form_store import FEATURE, Capture, Form
from sui_bot.restrictions.models import (
    Command,
    RestrictionConflict,
    RestrictionUnavailable,
    normalized_reason,
)
from sui_bot.restrictions.repository import Restrictions
from sui_bot.storage.timestamps import to_timestamp


class RestrictionEdits:
    def __init__(self, inputs: InputCoordinator, restrictions: Restrictions) -> None:
        self.inputs, self.restrictions = inputs, restrictions
        self.sessions = FormSessions(
            inputs,
            FEATURE,
            form_store.find,
            RestrictionUnavailable,
            frozenset({"input", "preview"}),
        )

    async def get(self, form_id: str, actor_id: int, *, now: datetime) -> Form:
        return await self.sessions.get(form_id, actor_id, now=now)

    async def begin(
        self,
        origin: View,
        telegram_id: int,
        blocked: bool,
        revision: int,
        update_id: int,
        *,
        now: datetime,
    ) -> Form:
        if not origin.requires_admin or not self.restrictions.administrator(origin.actor_id):
            raise NavigationUnavailable()
        if self.restrictions.administrator(telegram_id):
            raise RestrictionUnavailable()
        identifier, expires = uuid4().hex, min(origin.expires_at, now + timedelta(minutes=15))

        async def build(connection: aiosqlite.Connection) -> Target[Form]:
            await require_current(connection, origin, now=now)
            current = await store.last(connection, telegram_id)
            if (current.revision if current else 0) != revision or (
                bool(current and current.blocked) == blocked
            ):
                raise RestrictionConflict()
            await connection.execute(
                "INSERT INTO customer_restriction_forms(id,actor_id,origin_token,telegram_id,"
                "blocked,base_revision,phase,expires_at) VALUES(?,?,?,?,?,?,?,?)",
                (
                    identifier,
                    origin.actor_id,
                    origin.token,
                    telegram_id,
                    blocked,
                    revision,
                    "input" if blocked else "preview",
                    to_timestamp(expires),
                ),
            )
            form = await form_store.find(connection, identifier, origin.actor_id, to_timestamp(now))
            return Target(identifier, blocked, expires, form)

        _, form = await self.inputs.begin(origin.actor_id, FEATURE, update_id, build, now=now)
        return form

    async def capture(
        self, context: InputContext, text: str | None, update_id: int, *, now: datetime
    ) -> Capture:
        if context.feature != FEATURE:
            raise RestrictionUnavailable()

        async def accept(
            connection: aiosqlite.Connection, current: InputContext
        ) -> Change[Capture]:
            form = await form_store.find(
                connection, current.reference, current.actor_id, to_timestamp(now)
            )
            if form.phase != "input" or not form.blocked:
                raise RestrictionUnavailable()
            try:
                value = normalized_reason(text)
            except ValueError:
                return Change(Capture(None, True), True)
            if not value:
                return Change(Capture(None, True), True)
            await connection.execute(
                "UPDATE customer_restriction_forms SET reason=?,phase='preview',"
                "revision=revision+1 WHERE id=?",
                (value, form.id),
            )
            return Change(
                Capture(
                    await form_store.find(connection, form.id, form.actor_id, to_timestamp(now))
                ),
                False,
            )

        return await self.inputs.change(context, update_id, accept, now=now, require_input=True)

    async def input_again(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> Form:
        async def edit(connection: aiosqlite.Connection, form: Form) -> Change[Form]:
            if form.phase != "preview" or not form.blocked:
                raise RestrictionUnavailable()
            await connection.execute(
                "UPDATE customer_restriction_forms SET phase='input',revision=revision+1 "
                "WHERE id=?",
                (form.id,),
            )
            return Change(
                await form_store.find(connection, form.id, actor_id, to_timestamp(now)), True
            )

        return await self.sessions.change(form_id, actor_id, revision, update_id, edit, now)

    async def save(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> str:
        async def apply(connection: aiosqlite.Connection, form: Form) -> str:
            if form.phase != "preview":
                raise RestrictionUnavailable()
            await self.restrictions.apply(
                connection,
                Command(
                    actor_id=form.actor_id,
                    telegram_id=form.telegram_id,
                    blocked=form.blocked,
                    reason=form.reason,
                    expected_revision=form.base_revision,
                    command_id=form.id,
                    now=now,
                ),
            )
            await connection.execute(
                "UPDATE customer_restriction_forms SET phase='saved',saved_from_revision=revision,"
                "revision=revision+1 WHERE id=?",
                (form.id,),
            )
            return str(form.telegram_id)

        return await self.sessions.save(form_id, actor_id, revision, update_id, apply, now=now)

    async def cancel(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> None:
        async def discard(connection: aiosqlite.Connection, form: Form) -> None:
            await connection.execute(
                "UPDATE customer_restriction_forms SET phase='cancelled',revision=revision+1 "
                "WHERE id=?",
                (form.id,),
            )

        await self.sessions.cancel(form_id, actor_id, revision, update_id, discard, now=now)
