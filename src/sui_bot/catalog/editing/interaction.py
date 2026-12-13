"""Catalog staging, one-shot save and input ordering commit in the same transaction."""

from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.catalog import draft_store
from sui_bot.catalog import rows as catalog_rows
from sui_bot.catalog.editing import store
from sui_bot.catalog.editing.models import Capture, EditField, EditForm, EditPhase, EditUnavailable
from sui_bot.catalog.models import CatalogConflict, OfferMetadata
from sui_bot.content.codec import encode_entities
from sui_bot.content.models import RichText
from sui_bot.identifiers import positive
from sui_bot.interaction.models import Change, InputContext, InputUnavailable, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.timestamps import to_timestamp

FEATURE = "catalog.edit"


class CatalogEdits:
    def __init__(self, inputs: InputCoordinator) -> None:
        self.inputs = inputs

    async def get(self, form_id: str, actor_id: int, *, now: datetime) -> EditForm:
        async with self.inputs.database.connect() as connection:
            form = await store.find(connection, form_id, actor_id, to_timestamp(now))
        if form.phase != EditPhase.SAVED:
            try:
                await self._context(form_id, actor_id, now)
            except EditUnavailable:
                async with self.inputs.database.connect() as connection:
                    form = await store.find(connection, form_id, actor_id, to_timestamp(now))
                if form.phase != EditPhase.SAVED:
                    raise
        return form

    async def _context(self, form_id: str, actor_id: int, now: datetime) -> InputContext:
        current = await self.inputs.current(actor_id, now=now)
        if current is None or current.feature != FEATURE or current.reference != form_id:
            raise EditUnavailable()
        return current

    async def begin(
        self,
        origin: View,
        selected: EditField,
        update_id: int,
        *,
        offer_key: str | None = None,
        expected_revision: int | None = None,
        now: datetime,
    ) -> EditForm:
        if not origin.requires_admin or not isinstance(selected, EditField):
            raise NavigationUnavailable()
        if selected == EditField.NEW and (offer_key is not None or expected_revision is not None):
            raise EditUnavailable()
        form_id, expires = uuid4().hex, min(now + timedelta(hours=1), origin.expires_at)

        async def build(connection: aiosqlite.Connection) -> Target[EditForm]:
            await require_current(connection, origin, now=now)
            value = RichText("")
            if selected != EditField.NEW:
                if offer_key is None or expected_revision is None:
                    raise EditUnavailable()
                row = await draft_store.require_draft(
                    connection, draft_store.KEY.validate_python(offer_key)
                )
                if row["revision"] != expected_revision:
                    raise CatalogConflict()
                value = (
                    RichText(row["title"])
                    if selected == EditField.TITLE
                    else catalog_rows.metadata(row).description
                )
            await connection.execute(
                "INSERT INTO catalog_edit_forms(id,actor_id,origin_token,selected,offer_key,"
                "base_revision,value_text,entities_json,expires_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    form_id,
                    origin.actor_id,
                    origin.token,
                    selected,
                    offer_key,
                    expected_revision,
                    value.text,
                    encode_entities(value),
                    to_timestamp(expires),
                ),
            )
            form = await store.find(connection, form_id, origin.actor_id, to_timestamp(now))
            return Target(form_id, True, expires, form)

        _, form = await self.inputs.begin(origin.actor_id, FEATURE, update_id, build, now=now)
        return form

    async def capture(
        self,
        context: InputContext,
        value: RichText | None,
        update_id: int,
        *,
        now: datetime,
    ) -> Capture:
        if context.feature != FEATURE:
            raise EditUnavailable()

        async def accept(
            connection: aiosqlite.Connection, current: InputContext
        ) -> Change[Capture]:
            form = await store.find(
                connection, current.reference, current.actor_id, to_timestamp(now)
            )
            if form.phase != EditPhase.INPUT:
                raise EditUnavailable()
            try:
                if value is None:
                    raise ValueError("A catalog edit requires text")
                validated = store.validated_value(form, value)
            except ValueError:
                return Change(Capture(None, True), True)
            await store.preview(connection, form, validated)
            return Change(
                Capture(await store.find(connection, form.id, form.actor_id, to_timestamp(now))),
                False,
            )

        return await self.inputs.change(context, update_id, accept, now=now, require_input=True)

    async def _change[T](
        self,
        form_id: str,
        actor_id: int,
        revision: int,
        update_id: int,
        operation: Callable[[aiosqlite.Connection, EditForm], Awaitable[Change[T]]],
        now: datetime,
    ) -> T:
        current = await self._context(form_id, actor_id, now)

        async def apply(connection: aiosqlite.Connection, own: InputContext) -> Change[T]:
            form = await store.find(connection, own.reference, actor_id, to_timestamp(now))
            store.expect(form, revision, EditPhase.INPUT, EditPhase.PREVIEW)
            return await operation(connection, form)

        return await self.inputs.change(current, update_id, apply, now=now)

    async def input_again(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> EditForm:
        async def change(connection: aiosqlite.Connection, form: EditForm) -> Change[EditForm]:
            store.expect(form, revision, EditPhase.PREVIEW)
            await connection.execute(
                "UPDATE catalog_edit_forms SET phase='input',revision=revision+1 WHERE id=?",
                (form.id,),
            )
            return Change(await store.find(connection, form.id, actor_id, to_timestamp(now)), True)

        return await self._change(form_id, actor_id, revision, update_id, change, now)

    async def empty(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> EditForm:
        async def change(connection: aiosqlite.Connection, form: EditForm) -> Change[EditForm]:
            if form.selected != EditField.DESCRIPTION:
                raise EditUnavailable()
            await store.preview(connection, form, RichText(""))
            return Change(await store.find(connection, form.id, actor_id, to_timestamp(now)), False)

        return await self._change(form_id, actor_id, revision, update_id, change, now)

    async def save(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> str:
        known = await self.get(form_id, actor_id, now=now)
        if known.phase == EditPhase.SAVED:
            return await self._replay(known, revision, update_id, now)

        async def change(connection: aiosqlite.Connection, form: EditForm) -> Change[str]:
            store.expect(form, revision, EditPhase.PREVIEW)
            key = await self._save(connection, form, now)
            await connection.execute(
                "UPDATE catalog_edit_forms SET phase='saved',saved_from_revision=revision,"
                "revision=revision+1,result_key=? WHERE id=?",
                (key, form.id),
            )
            return Change(key, None)

        try:
            return await self._change(form_id, actor_id, revision, update_id, change, now)
        except InputUnavailable, EditUnavailable:
            async with self.inputs.database.connect() as connection:
                latest = await store.find(connection, form_id, actor_id, to_timestamp(now))
            return await self._replay(latest, revision, update_id, now)

    async def _replay(self, form: EditForm, revision: int, update_id: int, now: datetime) -> str:
        key = self._receipt(form, revision)
        with suppress(InputUnavailable):
            await self.inputs.record_update(form.actor_id, update_id, now=now)
        return key

    @staticmethod
    def _receipt(form: EditForm, revision: int) -> str:
        positive(revision)
        if (
            form.phase != EditPhase.SAVED
            or form.saved_from_revision != revision
            or form.result_key is None
        ):
            raise EditUnavailable()
        return form.result_key

    @staticmethod
    async def _save(connection: aiosqlite.Connection, form: EditForm, now: datetime) -> str:
        if form.selected == EditField.NEW:
            key = "plan_" + form.id
            await draft_store.create(connection, key, OfferMetadata(title=form.value.text), now=now)
            return key
        if form.offer_key is None or form.base_revision is None:
            raise EditUnavailable()
        row = await draft_store.require_draft(connection, form.offer_key)
        original = catalog_rows.metadata(row)
        metadata = OfferMetadata(
            title=form.value.text if form.selected == EditField.TITLE else row["title"],
            description=form.value
            if form.selected == EditField.DESCRIPTION
            else original.description,
        )
        await draft_store.edit_metadata(
            connection, form.offer_key, metadata, expected_revision=form.base_revision, now=now
        )
        return form.offer_key

    async def cancel(
        self, form_id: str, actor_id: int, revision: int, update_id: int, *, now: datetime
    ) -> None:
        known = await self.get(form_id, actor_id, now=now)
        if known.phase == EditPhase.SAVED:
            with suppress(InputUnavailable):
                await self.inputs.record_update(actor_id, update_id, now=now)
            return

        async def discard(connection: aiosqlite.Connection, form: EditForm) -> Change[None]:
            await connection.execute(
                "UPDATE catalog_edit_forms SET phase='cancelled',revision=revision+1 WHERE id=?",
                (form.id,),
            )
            return Change(None, None)

        await self._change(form_id, actor_id, revision, update_id, discard, now)
