"""Confirmed catalog edits reuse input ownership, ordering, cancellation and replay."""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.content.models import RichText
from sui_bot.interaction.forms import FormSessions
from sui_bot.interaction.models import Change, InputContext, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram_proxies import form_store
from sui_bot.telegram_proxies.edit_models import (
    Capture,
    EditUnavailable,
    Form,
    Request,
    input_phase,
)
from sui_bot.telegram_proxies.form_store import FEATURE, INPUT_PHASES


class ProxyEdits:
    def __init__(self, inputs: InputCoordinator, administrator: Callable[[int], bool]) -> None:
        self.inputs, self.administrator = inputs, administrator
        self.sessions = FormSessions(
            inputs, FEATURE, form_store.find, EditUnavailable, INPUT_PHASES | {"preview"}
        )

    def require(self, actor: int) -> None:
        if not self.administrator(actor):
            raise NavigationUnavailable()

    async def get(self, identifier: str, actor: int, *, now: datetime) -> Form:
        self.require(actor)
        return await self.sessions.get(identifier, actor, now=now)

    async def begin(self, origin: View, request: Request, update_id: int, *, now: datetime) -> Form:
        self.require(origin.actor_id)
        if not origin.requires_admin:
            raise NavigationUnavailable()
        identifier, expires = uuid4().hex, min(now + timedelta(minutes=30), origin.expires_at)
        phase = input_phase(request)

        async def build(connection: aiosqlite.Connection) -> Target[Form]:
            self.require(origin.actor_id)
            await require_current(connection, origin, now=now)
            draft = await form_store.starting_value(connection, request)
            await connection.execute(
                "INSERT INTO telegram_proxy_forms(id,actor_id,origin_token,request_json,"
                "draft_json,phase,expires_at) VALUES(?,?,?,?,?,?,?)",
                (
                    identifier,
                    origin.actor_id,
                    origin.token,
                    request.model_dump_json(),
                    draft.model_dump_json(),
                    phase,
                    to_timestamp(expires),
                ),
            )
            form = await form_store.find(connection, identifier, origin.actor_id, to_timestamp(now))
            return Target(identifier, phase in INPUT_PHASES, expires, form)

        _, form = await self.inputs.begin(origin.actor_id, FEATURE, update_id, build, now=now)
        return form

    async def capture(
        self, context: InputContext, value: RichText | None, update_id: int, *, now: datetime
    ) -> Capture:
        self.require(context.actor_id)
        if context.feature != FEATURE:
            raise EditUnavailable()

        async def accept(connection: aiosqlite.Connection, own: InputContext) -> Change[Capture]:
            self.require(own.actor_id)
            form = await form_store.find(connection, own.reference, own.actor_id, to_timestamp(now))
            if form.phase not in INPUT_PHASES:
                raise EditUnavailable()
            try:
                if value is None:
                    raise ValueError("A proxy field requires text")
                awaiting = await form_store.stage(connection, form, value.text)
            except ValueError:
                return Change(Capture(None, True), True)
            current = await form_store.find(connection, form.id, form.actor_id, to_timestamp(now))
            return Change(Capture(current), awaiting)

        return await self.inputs.change(context, update_id, accept, now=now, require_input=True)

    async def input_again(
        self, identifier: str, actor: int, revision: int, update_id: int, *, now: datetime
    ) -> Form:
        self.require(actor)

        async def change(connection: aiosqlite.Connection, form: Form) -> Change[Form]:
            self.require(actor)
            phase = input_phase(form.request)
            if form.phase != "preview" or phase not in INPUT_PHASES:
                raise EditUnavailable()
            await connection.execute(
                "UPDATE telegram_proxy_forms SET phase=?,revision=revision+1 WHERE id=?",
                (phase, form.id),
            )
            return Change(
                await form_store.find(connection, form.id, actor, to_timestamp(now)), True
            )

        return await self.sessions.change(identifier, actor, revision, update_id, change, now)

    async def save(
        self, identifier: str, actor: int, revision: int, update_id: int, *, now: datetime
    ) -> str:
        self.require(actor)

        async def apply(connection: aiosqlite.Connection, form: Form) -> str:
            self.require(actor)
            return await form_store.apply(connection, form, now)

        return await self.sessions.save(identifier, actor, revision, update_id, apply, now=now)

    async def cancel(
        self, identifier: str, actor: int, revision: int, update_id: int, *, now: datetime
    ) -> None:
        self.require(actor)

        async def discard(connection: aiosqlite.Connection, form: Form) -> None:
            self.require(actor)
            await connection.execute(
                "UPDATE telegram_proxy_forms SET phase='cancelled',revision=revision+1 WHERE id=?",
                (form.id,),
            )

        await self.sessions.cancel(identifier, actor, revision, update_id, discard, now=now)
