"""Text publication, native entities, receipt and input completion commit together."""

from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.content import store as content_store
from sui_bot.content.codec import encode_entities
from sui_bot.content.editing import store
from sui_bot.content.editing.models import TextCapture, TextEditUnavailable, TextForm
from sui_bot.content.models import RichText
from sui_bot.identifiers import positive
from sui_bot.interaction.forms import FormSessions
from sui_bot.interaction.models import Change, InputContext, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.timestamps import to_timestamp

FEATURE = "content.edit"


class TextEdits:
    def __init__(self, inputs: InputCoordinator) -> None:
        self.inputs = inputs
        self.sessions = FormSessions(
            inputs, FEATURE, store.find, TextEditUnavailable, frozenset({"input", "preview"})
        )

    async def get(self, form_id: str, actor_id: int, *, now: datetime) -> TextForm:
        return await self.sessions.get(form_id, actor_id, now=now)

    async def begin(
        self, origin: View, key: str, update_id: int, *, expected_revision: int, now: datetime
    ) -> TextForm:
        store.template(key)
        positive(expected_revision)
        if not origin.requires_admin:
            raise NavigationUnavailable()
        form_id, expires = uuid4().hex, min(now + timedelta(hours=1), origin.expires_at)

        async def build(connection: aiosqlite.Connection) -> Target[TextForm]:
            await require_current(connection, origin, now=now)
            try:
                original = await content_store.snapshot(connection, key)
            except KeyError:
                raise TextEditUnavailable() from None
            if original.revision != expected_revision:
                raise content_store.ContentConflict(key)
            await connection.execute(
                "INSERT INTO content_edit_forms(id,actor_id,origin_token,content_key,"
                "base_revision,value_text,entities_json,expires_at) VALUES(?,?,?,?,?,?,?,?)",
                (
                    form_id,
                    origin.actor_id,
                    origin.token,
                    key,
                    original.revision,
                    original.value.text,
                    encode_entities(original.value),
                    to_timestamp(expires),
                ),
            )
            form = await store.find(connection, form_id, origin.actor_id, to_timestamp(now))
            return Target(form_id, True, expires, form)

        _, form = await self.inputs.begin(origin.actor_id, FEATURE, update_id, build, now=now)
        return form

    async def capture(
        self, context: InputContext, value: RichText | None, update_id: int, *, now: datetime
    ) -> TextCapture:
        if context.feature != FEATURE:
            raise TextEditUnavailable()

        async def accept(
            connection: aiosqlite.Connection, current: InputContext
        ) -> Change[TextCapture]:
            form = await store.find(
                connection, current.reference, current.actor_id, to_timestamp(now)
            )
            if form.phase != "input":
                raise TextEditUnavailable()
            try:
                if value is None:
                    raise ValueError("A text edit requires native text")
                staged = await store.preview(connection, form, value, now=now)
            except ValueError:
                return Change(TextCapture(None, True), True)
            return Change(TextCapture(staged), False)

        return await self.inputs.change(context, update_id, accept, now=now, require_input=True)

    async def input_again(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> TextForm:
        async def change(connection: aiosqlite.Connection, form: TextForm) -> Change[TextForm]:
            if form.phase != "preview":
                raise TextEditUnavailable()
            await connection.execute(
                "UPDATE content_edit_forms SET phase='input',revision=revision+1 WHERE id=?",
                (form.id,),
            )
            return Change(await store.find(connection, form.id, actor_id, to_timestamp(now)), True)

        return await self.sessions.change(form_id, actor_id, revision, update_id, change, now)

    async def empty(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> TextForm:
        async def change(connection: aiosqlite.Connection, form: TextForm) -> Change[TextForm]:
            return Change(await store.preview(connection, form, RichText(""), now=now), False)

        return await self.sessions.change(form_id, actor_id, revision, update_id, change, now)

    async def save(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> str:
        async def commit(connection: aiosqlite.Connection, form: TextForm) -> str:
            if form.phase != "preview":
                raise TextEditUnavailable()
            value = store.template(form.content_key).validate(form.value)
            await content_store.update(connection, form.content_key, value, form.base_revision)
            await connection.execute(
                "UPDATE content_edit_forms SET phase='saved',saved_from_revision=revision,"
                "revision=revision+1 WHERE id=?",
                (form.id,),
            )
            return form.content_key

        return await self.sessions.save(form_id, actor_id, revision, update_id, commit, now=now)

    async def cancel(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> None:
        async def discard(connection: aiosqlite.Connection, form: TextForm) -> None:
            await connection.execute(
                "UPDATE content_edit_forms SET phase='cancelled',revision=revision+1 WHERE id=?",
                (form.id,),
            )

        await self.sessions.cancel(form_id, actor_id, revision, update_id, discard, now=now)
