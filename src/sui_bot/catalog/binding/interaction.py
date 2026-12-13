"""Read current group facts outside SQL writes, then confirm the reviewed local mapping."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import aiosqlite
from pydantic import TypeAdapter

from sui_bot.catalog import draft_store
from sui_bot.catalog.binding import store
from sui_bot.catalog.binding.models import (
    BindingForm,
    GroupBinding,
    GroupChanged,
    GroupReader,
    GroupUnavailable,
)
from sui_bot.identifiers import positive
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.models import AccessProfile, Reference
from sui_bot.interaction.forms import FormSessions
from sui_bot.interaction.models import Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import View
from sui_bot.storage.timestamps import to_timestamp

FEATURE = "catalog.binding"
REFERENCE = TypeAdapter(Reference)


def utc_now() -> datetime:
    return datetime.now(UTC)


class GroupBindings:
    def __init__(
        self,
        inputs: InputCoordinator,
        reader: GroupReader | None,
        panel_id: str | None,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if (reader is None) != (panel_id is None):
            raise ValueError("A panel reader and identity must be configured together")
        self.inputs, self.reader, self.panel_id, self.clock = (
            inputs,
            reader,
            REFERENCE.validate_python(panel_id) if panel_id is not None else None,
            clock,
        )
        self.sessions = FormSessions(
            inputs, FEATURE, store.find, GroupUnavailable, frozenset({"preview"})
        )

    async def read_group(self, profile_id: str) -> AccessProfile:
        if self.reader is None or self.panel_id is None:
            raise GroupUnavailable()
        identifier = REFERENCE.validate_python(profile_id)
        capabilities = await self.reader.capabilities()
        if capabilities.panel_id != self.panel_id:
            raise GroupUnavailable()
        capabilities.require_read("access_profiles.get")
        value = await self.reader.access_profile(identifier)
        if (
            value.id != identifier
            or not value.enabled
            or value.locations.availability != "available"
            or value.ip_limit.mode == "unavailable"
        ):
            raise GroupUnavailable()
        try:
            positive(value.revision)
        except ValueError:
            raise GroupUnavailable() from None
        return value

    async def get(self, form_id: str, actor_id: int) -> BindingForm:
        return await self.sessions.get(form_id, actor_id, now=self.clock())

    async def binding(self, key: str) -> GroupBinding | None:
        identifier = draft_store.KEY.validate_python(key)
        async with self.inputs.database.connect() as connection:
            return await store.binding(connection, identifier)

    async def begin(
        self, origin: View, key: str, expected_revision: int, profile_id: str, update_id: int
    ) -> BindingForm:
        identifier = draft_store.KEY.validate_python(key)
        async with self.inputs.database.connect() as connection:
            await store.require_source(
                connection, origin, identifier, expected_revision, self.clock()
            )
        profile = await self.read_group(profile_id)
        panel_id = self.panel_id
        if panel_id is None:
            raise GroupUnavailable()
        now = self.clock()
        form_id, expires = uuid4().hex, min(now + timedelta(hours=1), origin.expires_at)

        async def build(connection: aiosqlite.Connection) -> Target[BindingForm]:
            await store.require_source(connection, origin, identifier, expected_revision, now)
            await connection.execute(
                "INSERT INTO catalog_binding_forms(id,actor_id,origin_token,offer_key,"
                "base_revision,panel_id,profile_json,expires_at) VALUES(?,?,?,?,?,?,?,?)",
                (
                    form_id,
                    origin.actor_id,
                    origin.token,
                    identifier,
                    expected_revision,
                    panel_id,
                    profile.model_dump_json(),
                    to_timestamp(expires),
                ),
            )
            form = await store.find(connection, form_id, origin.actor_id, to_timestamp(now))
            return Target(form_id, False, expires, form)

        _, form = await self.inputs.begin(origin.actor_id, FEATURE, update_id, build, now=now)
        return form

    async def save(self, form_id: str, actor_id: int, revision: int, update_id: int) -> str:
        known = await self.get(form_id, actor_id)
        if known.phase == "saved":
            return await self.sessions.replay(known, revision, update_id, self.clock())
        positive(revision)
        if known.revision != revision or known.panel_id != self.panel_id:
            raise GroupUnavailable()
        try:
            current = await self.read_group(known.profile.id)
            if current != known.profile:
                raise GroupChanged()
        except PanelError, GroupChanged, GroupUnavailable:
            latest = await self.get(form_id, actor_id)
            if latest.phase != "saved":
                raise
            return await self.sessions.replay(latest, revision, update_id, self.clock())
        now = self.clock()

        async def commit(connection: aiosqlite.Connection, form: BindingForm) -> str:
            if form.panel_id != self.panel_id or form.profile != current:
                raise GroupChanged()
            return await store.apply(connection, form, now=now)

        return await self.sessions.save(form_id, actor_id, revision, update_id, commit, now=now)

    async def cancel(self, form_id: str, actor_id: int, revision: int, update_id: int) -> None:
        async def discard(connection: aiosqlite.Connection, form: BindingForm) -> None:
            await connection.execute(
                "UPDATE catalog_binding_forms SET phase='cancelled',revision=revision+1 WHERE id=?",
                (form.id,),
            )

        await self.sessions.cancel(
            form_id, actor_id, revision, update_id, discard, now=self.clock()
        )
