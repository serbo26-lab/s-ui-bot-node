"""Confirmed trial policy changes reuse the shared durable form/input transaction."""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.features.models import FeatureConflict, PolicyRevision
from sui_bot.interaction.forms import FormSessions
from sui_bot.interaction.models import Change, InputContext, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.trials import settings, settings_store
from sui_bot.trials.settings import (
    SettingField,
    SettingsConflict,
    SettingsSnapshot,
    SettingsUnavailable,
)
from sui_bot.trials.settings_store import FEATURE, Capture, SettingsForm


class TrialSettingsEdits:
    def __init__(self, inputs: InputCoordinator, administrator: Callable[[int], bool]) -> None:
        self.inputs, self.administrator = inputs, administrator
        self.sessions = FormSessions(
            inputs,
            FEATURE,
            settings_store.find,
            SettingsUnavailable,
            frozenset({"input", "preview"}),
        )

    def require(self, actor_id: int) -> None:
        if not self.administrator(actor_id):
            raise NavigationUnavailable()

    async def current(self) -> SettingsSnapshot:
        async with self.inputs.database.connect() as connection:
            await connection.execute("BEGIN")
            return await settings.snapshot(connection)

    async def get(self, form_id: str, actor_id: int, *, now: datetime) -> SettingsForm:
        self.require(actor_id)
        return await self.sessions.get(form_id, actor_id, now=now)

    async def begin(
        self,
        origin: View,
        selected: SettingField,
        revision: int,
        policy: PolicyRevision,
        update_id: int,
        *,
        now: datetime,
    ) -> SettingsForm:
        self.require(origin.actor_id)
        if not origin.requires_admin:
            raise NavigationUnavailable()
        selected = SettingField(selected)
        identifier, expires = uuid4().hex, min(origin.expires_at, now + timedelta(minutes=15))

        async def build(connection: aiosqlite.Connection) -> Target[SettingsForm]:
            self.require(origin.actor_id)
            await require_current(connection, origin, now=now)
            current = await settings.snapshot(connection)
            if current.settings.revision != revision or (
                selected == SettingField.ENABLED and current.policy.revision != policy
            ):
                raise SettingsConflict()
            before = current.value(selected)
            await connection.execute(
                "INSERT INTO trial_settings_forms(id,actor_id,origin_token,selected,base_revision,"
                "policy_json,previous_value,value,phase,expires_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    identifier,
                    origin.actor_id,
                    origin.token,
                    selected.value,
                    revision,
                    current.policy.revision.model_dump_json(),
                    before,
                    1 - before if selected.toggle else None,
                    "preview" if selected.toggle else "input",
                    to_timestamp(expires),
                ),
            )
            form = await settings_store.find(
                connection, identifier, origin.actor_id, to_timestamp(now)
            )
            return Target(identifier, not selected.toggle, expires, form)

        _, form = await self.inputs.begin(origin.actor_id, FEATURE, update_id, build, now=now)
        return form

    async def capture(
        self, context: InputContext, text: str | None, update_id: int, *, now: datetime
    ) -> Capture:
        self.require(context.actor_id)
        if context.feature != FEATURE:
            raise SettingsUnavailable()

        async def accept(connection: aiosqlite.Connection, own: InputContext) -> Change[Capture]:
            self.require(own.actor_id)
            form = await settings_store.find(
                connection, own.reference, own.actor_id, to_timestamp(now)
            )
            if form.phase != "input":
                raise SettingsUnavailable()
            try:
                value = settings.numeric_value(form.selected, text, now)
            except ValueError:
                return Change(Capture(None, True), True)
            await connection.execute(
                "UPDATE trial_settings_forms SET value=?,phase='preview',revision=revision+1 "
                "WHERE id=?",
                (value, form.id),
            )
            return Change(
                Capture(
                    await settings_store.find(connection, form.id, form.actor_id, to_timestamp(now))
                ),
                False,
            )

        return await self.inputs.change(context, update_id, accept, now=now, require_input=True)

    async def input_again(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> SettingsForm:
        self.require(actor_id)

        async def edit(
            connection: aiosqlite.Connection, form: SettingsForm
        ) -> Change[SettingsForm]:
            self.require(form.actor_id)
            if form.phase != "preview" or form.selected.toggle:
                raise SettingsUnavailable()
            await connection.execute(
                "UPDATE trial_settings_forms SET phase='input',revision=revision+1 WHERE id=?",
                (form.id,),
            )
            return Change(
                await settings_store.find(connection, form.id, actor_id, to_timestamp(now)), True
            )

        return await self.sessions.change(form_id, actor_id, revision, update_id, edit, now)

    async def save(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> str:
        self.require(actor_id)

        async def apply(connection: aiosqlite.Connection, form: SettingsForm) -> str:
            self.require(form.actor_id)
            if form.phase != "preview" or form.value is None:
                raise SettingsUnavailable()
            current = await settings.snapshot(connection)
            if current.settings.revision != form.base_revision:
                raise SettingsConflict()
            if (
                form.selected == SettingField.ENABLED
                and current.policy.revision != form.policy_revision
            ):
                raise FeatureConflict()
            await settings.configure(connection, current, form.selected, form.value, now)
            await connection.execute(
                "UPDATE trial_settings_forms SET phase='saved',saved_from_revision=revision,"
                "revision=revision+1 WHERE id=?",
                (form.id,),
            )
            return form.selected.value

        return await self.sessions.save(form_id, actor_id, revision, update_id, apply, now=now)

    async def cancel(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> None:
        self.require(actor_id)

        async def discard(connection: aiosqlite.Connection, form: SettingsForm) -> None:
            self.require(form.actor_id)
            await connection.execute(
                "UPDATE trial_settings_forms SET phase='cancelled',revision=revision+1 WHERE id=?",
                (form.id,),
            )

        await self.sessions.cancel(form_id, actor_id, revision, update_id, discard, now=now)
