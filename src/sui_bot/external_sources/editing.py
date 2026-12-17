"""Confirmed source edits reuse shared input ownership, ordering and saved receipts."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.external_sources import form_store, staging
from sui_bot.external_sources.checks import Downloader, SubscriptionValidator
from sui_bot.external_sources.edit_models import (
    EDITABLE_PHASES,
    INPUT_PHASES,
    Capture,
    EditUnavailable,
    Form,
    Request,
    input_phase,
)
from sui_bot.external_sources.fetch import SourceFetchError, fetch
from sui_bot.external_sources.models import PreparedSource
from sui_bot.external_sources.preparation import prepare
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.interaction.forms import FormSessions
from sui_bot.interaction.models import Change, InputContext, InputUnavailable, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.timestamps import to_timestamp


class SourceEdits:
    def __init__(
        self,
        inputs: InputCoordinator,
        administrator: Callable[[int], bool],
        *,
        download: Downloader = fetch,
        validate_subscription: SubscriptionValidator | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.inputs, self.administrator = inputs, administrator
        self.download, self.validate_subscription, self.clock = (
            download,
            validate_subscription,
            clock,
        )
        self.sessions = FormSessions(
            inputs, form_store.FEATURE, form_store.find, EditUnavailable, EDITABLE_PHASES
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
                "INSERT INTO external_source_forms(id,actor_id,origin_token,request_json,"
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

        _, form = await self.inputs.begin(
            origin.actor_id, form_store.FEATURE, update_id, build, now=now
        )
        return form

    async def capture(
        self, context: InputContext, value: bytes | str | None, update_id: int, *, now: datetime
    ) -> Capture:
        self.require(context.actor_id)
        if context.feature != form_store.FEATURE:
            raise EditUnavailable()
        if update_id <= context.after_update_id:
            raise InputUnavailable()
        known = await self.get(context.reference, context.actor_id, now=now)
        candidate, invalid = await self._prepare(known, value)

        async def accept(connection: aiosqlite.Connection, own: InputContext) -> Change[Capture]:
            self.require(own.actor_id)
            form = await form_store.find(
                connection, own.reference, own.actor_id, to_timestamp(self.clock())
            )
            if form.revision != known.revision or form.phase not in INPUT_PHASES:
                raise EditUnavailable()
            if invalid:
                return Change(Capture(None, True), True)
            if form.phase == "name" and isinstance(value, str):
                try:
                    result = await staging.text(connection, form, value)
                except ValueError:
                    return Change(Capture(None, True), True)
            elif candidate is not None:
                result = await staging.prepared(
                    connection, form, candidate.value, candidate.checked_at
                )
            else:
                return Change(Capture(None, True), True)
            return Change(Capture(result), result.phase in INPUT_PHASES)

        return await self.inputs.change(
            context, update_id, accept, now=self.clock(), require_input=True
        )

    async def _prepare(
        self, form: Form, value: bytes | str | None
    ) -> tuple[PreparedSource | None, bool]:
        if form.phase != "payload":
            return None, value is None
        if value is None or form.draft.name is None or form.draft.delivery is None:
            return None, True
        try:
            return await prepare(
                form.draft.name,
                value,
                form.draft.delivery,
                clock=self.clock,
                download=self.download,
                validate_subscription=self.validate_subscription,
            ), False
        except SourceFetchError, PanelError:
            return None, True

    async def choose(
        self,
        identifier: str,
        actor: int,
        revision: int,
        update_id: int,
        command: str,
        *,
        now: datetime,
        key: str | None = None,
    ) -> Form:
        self.require(actor)

        async def change(connection: aiosqlite.Connection, form: Form) -> Change[Form]:
            self.require(actor)
            result = await staging.choose(connection, form, command, key)
            return Change(result, result.phase in INPUT_PHASES)

        return await self.sessions.change(identifier, actor, revision, update_id, change, now)

    async def input_again(
        self, identifier: str, actor: int, revision: int, update_id: int, *, now: datetime
    ) -> Form:
        self.require(actor)

        async def change(connection: aiosqlite.Connection, form: Form) -> Change[Form]:
            self.require(actor)
            phase = input_phase(form.request)
            if form.phase != "preview" or phase == "preview":
                raise EditUnavailable()
            result = await form_store.stage(connection, form, form.draft, phase)
            return Change(result, phase in INPUT_PHASES)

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
            await form_store.cancel(connection, form.id, actor)

        await self.sessions.cancel(identifier, actor, revision, update_id, discard, now=now)
