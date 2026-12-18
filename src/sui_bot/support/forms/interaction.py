"""Use the shared coordinator for topic/message/cancel transitions atomically."""

from collections.abc import Awaitable, Callable
from datetime import datetime

import aiosqlite

from sui_bot.identifiers import positive
from sui_bot.interaction.models import Change, InputContext, InputUnavailable, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.support.forms import capture, start
from sui_bot.support.forms.models import Capture, Form, FormKind, FormPhase, FormUnavailable
from sui_bot.support.forms.store import FEATURE, cancel, find
from sui_bot.support.models import Actor, Payload

ModeCheck = Callable[[aiosqlite.Connection, Form, datetime], Awaitable[bool]]


class SupportInputs:
    def __init__(self, coordinator: InputCoordinator) -> None:
        self.coordinator = coordinator

    async def get(self, form_id: str, actor: Actor, *, now: datetime) -> Form:
        async with self.coordinator.database.connect() as connection:
            await connection.execute("BEGIN")
            form = await find(connection, form_id, actor, now)
        if form.phase in {FormPhase.TOPIC, FormPhase.MESSAGE}:
            await self._context(form_id, actor, now)
        return form

    async def begin(
        self,
        actor: Actor,
        kind: FormKind,
        *,
        ticket_id: int | None = None,
        username: str | None = None,
        origin_token: str,
        after_message_id: int,
        update_id: int,
        now: datetime,
    ) -> Form:
        async def build(connection: aiosqlite.Connection) -> Target[Form]:
            form = await start.begin(
                connection,
                actor,
                kind,
                ticket_id=ticket_id,
                username=username,
                origin_token=origin_token,
                after_message_id=after_message_id,
                now=now,
            )
            return Target(form.id, True, form.expires_at, form)

        _, form = await self.coordinator.begin(actor.user_id, FEATURE, update_id, build, now=now)
        return form

    async def _context(self, form_id: str, actor: Actor, now: datetime) -> InputContext:
        current = await self.coordinator.current(actor.user_id, now=now)
        if current is None or current.feature != FEATURE or current.reference != form_id:
            raise FormUnavailable()
        return current

    async def capture(
        self,
        context: InputContext,
        actor: Actor,
        update_id: int,
        message_id: int,
        read: Callable[[], Payload],
        *,
        group_id: str | None = None,
        confirmed: ModeCheck | None = None,
        now: datetime,
    ) -> Capture:
        positive(message_id)
        if context.actor_id != actor.user_id or context.feature != FEATURE:
            raise InputUnavailable()

        async def apply(connection: aiosqlite.Connection, current: InputContext) -> Change[Capture]:
            form = await find(connection, current.reference, actor, now)
            if form.phase not in {FormPhase.TOPIC, FormPhase.MESSAGE}:
                raise FormUnavailable()
            if confirmed is not None and not await confirmed(connection, form, now):
                return Change(Capture(form, rejection="mode_unconfirmed"), True)
            result = await capture.capture(connection, form, actor, message_id, read, group_id, now)
            if group_id is not None and (
                result.value.invalid or result.value.rejection is not None
            ):
                await connection.execute(
                    "INSERT OR IGNORE INTO support_rejected_groups(actor_id,group_id) VALUES(?,?)",
                    (actor.user_id, group_id),
                )
            return result

        return await self.coordinator.change(context, update_id, apply, now=now, require_input=True)

    async def cancel(self, form_id: str, actor: Actor, update_id: int, *, now: datetime) -> None:
        context = await self._context(form_id, actor, now)

        async def discard(connection: aiosqlite.Connection, current: InputContext) -> Change[None]:
            await find(connection, current.reference, actor, now)
            await cancel(connection, current.reference, actor.user_id)
            return Change(None, None)

        await self.coordinator.change(context, update_id, discard, now=now)
