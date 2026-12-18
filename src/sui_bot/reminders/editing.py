"""A confirmed policy edit and input completion share the existing write transaction."""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.interaction.forms import FormSessions
from sui_bot.interaction.models import Change, InputContext, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.reminders import form_store, settings
from sui_bot.reminders.fields import Selection, encode_policy
from sui_bot.reminders.form_store import FEATURE, Capture, PolicyForm
from sui_bot.reminders.models import Policy
from sui_bot.reminders.settings import SettingsConflict, SettingsSnapshot, SettingsUnavailable
from sui_bot.storage.timestamps import to_timestamp


class ReminderPolicyEdits:
    def __init__(self, inputs: InputCoordinator, administrator: Callable[[int], bool]) -> None:
        self.inputs, self.administrator = inputs, administrator
        self.sessions = FormSessions(
            inputs, FEATURE, form_store.find, SettingsUnavailable, frozenset({"input", "preview"})
        )

    def require(self, actor: int) -> None:
        if not self.administrator(actor):
            raise NavigationUnavailable()

    async def current(self) -> SettingsSnapshot:
        return await settings.ReminderSettings(self.inputs.database).read()

    async def get(self, identifier: str, actor: int, *, now: datetime) -> PolicyForm:
        self.require(actor)
        return await self.sessions.get(identifier, actor, now=now)

    async def begin(
        self, origin: View, selection: Selection, revision: int, update_id: int, *, now: datetime
    ) -> PolicyForm:
        self.require(origin.actor_id)
        if not origin.requires_admin:
            raise NavigationUnavailable()
        identifier = uuid4().hex
        expires = min(origin.expires_at, now + timedelta(minutes=15))

        async def create(connection: aiosqlite.Connection) -> Target[PolicyForm]:
            self.require(origin.actor_id)
            await require_current(connection, origin, now=now)
            current = await settings.snapshot(connection)
            if current.revision != revision:
                raise SettingsConflict()
            draft = (
                selection.apply(current.policy, 1 - selection.value(current.policy))
                if selection.toggle
                else None
            )
            await connection.execute(
                "INSERT INTO reminder_policy_forms(id,actor_id,origin_token,selection_json,"
                "base_revision,before_json,draft_json,phase,expires_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    identifier,
                    origin.actor_id,
                    origin.token,
                    selection.encode(),
                    revision,
                    encode_policy(current.policy),
                    encode_policy(draft) if draft else None,
                    "preview" if draft else "input",
                    to_timestamp(expires),
                ),
            )
            form = await form_store.find(connection, identifier, origin.actor_id, to_timestamp(now))
            return Target(identifier, not selection.toggle, expires, form)

        _, form = await self.inputs.begin(origin.actor_id, FEATURE, update_id, create, now=now)
        return form

    async def capture(
        self, context: InputContext, text: str | None, update_id: int, *, now: datetime
    ) -> Capture:
        self.require(context.actor_id)
        if context.feature != FEATURE:
            raise SettingsUnavailable()

        async def accept(connection: aiosqlite.Connection, own: InputContext) -> Change[Capture]:
            self.require(own.actor_id)
            form = await form_store.find(connection, own.reference, own.actor_id, to_timestamp(now))
            if form.phase != "input" or form.selection.toggle:
                raise SettingsUnavailable()
            try:
                draft = form.selection.apply(form.before, form.selection.parse(text))
            except ValueError:
                return Change(Capture(None, True), True)
            return Change(
                Capture(await self._revise(connection, form, "preview", now, draft)), False
            )

        return await self.inputs.change(context, update_id, accept, now=now, require_input=True)

    async def _revise(
        self,
        connection: aiosqlite.Connection,
        form: PolicyForm,
        phase: str,
        now: datetime,
        draft: Policy | None = None,
    ) -> PolicyForm:
        await connection.execute(
            "UPDATE reminder_policy_forms SET phase=?,draft_json=?,revision=revision+1 WHERE id=?",
            (phase, encode_policy(draft) if draft is not None else None, form.id),
        )
        return await form_store.find(connection, form.id, form.actor_id, to_timestamp(now))

    async def input_again(
        self, identifier: str, actor: int, revision: int, update_id: int, *, now: datetime
    ) -> PolicyForm:
        self.require(actor)

        async def reopen(connection: aiosqlite.Connection, form: PolicyForm) -> Change[PolicyForm]:
            self.require(actor)
            if form.phase != "preview" or form.selection.toggle:
                raise SettingsUnavailable()
            return Change(await self._revise(connection, form, "input", now), True)

        return await self.sessions.change(identifier, actor, revision, update_id, reopen, now)

    async def save(
        self, identifier: str, actor: int, revision: int, update_id: int, *, now: datetime
    ) -> str:
        self.require(actor)

        async def commit(connection: aiosqlite.Connection, form: PolicyForm) -> str:
            self.require(actor)
            if form.phase != "preview" or form.draft is None:
                raise SettingsUnavailable()
            await settings.configure(
                connection, SettingsSnapshot(form.base_revision, form.before), form.draft
            )
            await connection.execute(
                "UPDATE reminder_policy_forms SET phase='saved',saved_from_revision=revision,"
                "revision=revision+1 WHERE id=?",
                (form.id,),
            )
            return form.selection.encode()

        return await self.sessions.save(identifier, actor, revision, update_id, commit, now=now)

    async def cancel(
        self, identifier: str, actor: int, revision: int, update_id: int, *, now: datetime
    ) -> None:
        self.require(actor)

        async def discard(connection: aiosqlite.Connection, form: PolicyForm) -> None:
            self.require(actor)
            await form_store.cancel_form(connection, form.id, actor)

        await self.sessions.cancel(identifier, actor, revision, update_id, discard, now=now)
