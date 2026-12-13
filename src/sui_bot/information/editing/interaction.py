"""Input ownership, staged metadata, publication and saved receipts commit atomically."""

from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.content.models import RichText
from sui_bot.information.editing import store
from sui_bot.information.editing.models import (
    LinkCapture,
    LinkEditUnavailable,
    LinkForm,
    LinkRequest,
)
from sui_bot.interaction.forms import FormSessions
from sui_bot.interaction.models import Change, InputContext, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.timestamps import to_timestamp

FEATURE = "information.link.edit"
INPUT_PHASES = frozenset({"label", "url"})


def input_phase(request: LinkRequest) -> str:
    if request.action in {"create", "label"}:
        return "label"
    return "url" if request.action == "url" else "preview"


class LinkEdits:
    def __init__(self, inputs: InputCoordinator) -> None:
        self.inputs = inputs
        self.sessions = FormSessions(
            inputs, FEATURE, store.find, LinkEditUnavailable, INPUT_PHASES | {"preview"}
        )

    async def get(self, form_id: str, actor_id: int, *, now: datetime) -> LinkForm:
        return await self.sessions.get(form_id, actor_id, now=now)

    async def begin(
        self, origin: View, request: LinkRequest, update_id: int, *, now: datetime
    ) -> LinkForm:
        if not origin.requires_admin:
            raise NavigationUnavailable()
        form_id, expires = uuid4().hex, min(now + timedelta(hours=1), origin.expires_at)
        phase = input_phase(request)

        async def build(connection: aiosqlite.Connection) -> Target[LinkForm]:
            await require_current(connection, origin, now=now)
            label, url, enabled = await store.starting_value(connection, request)
            await connection.execute(
                "INSERT INTO information_link_forms(id,actor_id,origin_token,action,base_revision,"
                "target,phase,label,url,enabled,expires_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    form_id,
                    origin.actor_id,
                    origin.token,
                    request.action,
                    request.revision,
                    request.target,
                    phase,
                    label,
                    url,
                    enabled,
                    to_timestamp(expires),
                ),
            )
            form = await store.find(connection, form_id, origin.actor_id, to_timestamp(now))
            return Target(form_id, phase in INPUT_PHASES, expires, form)

        _, form = await self.inputs.begin(origin.actor_id, FEATURE, update_id, build, now=now)
        return form

    async def capture(
        self, context: InputContext, value: RichText | None, update_id: int, *, now: datetime
    ) -> LinkCapture:
        if context.feature != FEATURE:
            raise LinkEditUnavailable()

        async def accept(
            connection: aiosqlite.Connection, current: InputContext
        ) -> Change[LinkCapture]:
            form = await store.find(
                connection, current.reference, current.actor_id, to_timestamp(now)
            )
            if form.phase not in INPUT_PHASES:
                raise LinkEditUnavailable()
            try:
                if value is None:
                    raise ValueError("A link input needs plain text")
                awaiting = await store.stage(connection, form, value.text)
            except ValueError:
                return Change(LinkCapture(None, True), True)
            staged = await store.find(connection, form.id, form.actor_id, to_timestamp(now))
            return Change(LinkCapture(staged), awaiting)

        return await self.inputs.change(context, update_id, accept, now=now, require_input=True)

    async def input_again(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> LinkForm:
        async def change(connection: aiosqlite.Connection, form: LinkForm) -> Change[LinkForm]:
            phase = input_phase(form.request)
            if form.phase != "preview" or phase not in INPUT_PHASES:
                raise LinkEditUnavailable()
            await connection.execute(
                "UPDATE information_link_forms SET phase=?,revision=revision+1 WHERE id=?",
                (phase, form.id),
            )
            return Change(await store.find(connection, form.id, actor_id, to_timestamp(now)), True)

        return await self.sessions.change(form_id, actor_id, revision, update_id, change, now)

    async def save(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> str:
        return await self.sessions.save(
            form_id, actor_id, revision, update_id, store.apply, now=now
        )

    async def cancel(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> None:
        async def discard(connection: aiosqlite.Connection, form: LinkForm) -> None:
            await connection.execute(
                "UPDATE information_link_forms SET phase='cancelled',revision=revision+1 "
                "WHERE id=?",
                (form.id,),
            )

        await self.sessions.cancel(form_id, actor_id, revision, update_id, discard, now=now)
