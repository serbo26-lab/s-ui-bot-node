"""Period staging shares the input coordinator and metadata saved-form lifecycle."""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.catalog import draft_store
from sui_bot.catalog.periods import store
from sui_bot.catalog.periods.models import PeriodCapture, PeriodEditUnavailable, PeriodForm
from sui_bot.catalog.periods.values import PeriodField, PeriodValues
from sui_bot.interaction.forms import FormSessions
from sui_bot.interaction.models import Change, InputContext, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.timestamps import to_timestamp

FEATURE = "catalog.period"


class PeriodEdits:
    def __init__(self, inputs: InputCoordinator) -> None:
        self.inputs = inputs
        self.sessions = FormSessions(
            inputs, FEATURE, store.find, PeriodEditUnavailable, frozenset({"editing"})
        )

    async def get(self, form_id: str, actor_id: int, *, now: datetime) -> PeriodForm:
        return await self.sessions.get(form_id, actor_id, now=now)

    async def begin(
        self,
        origin: View,
        key: str,
        expected_revision: int,
        update_id: int,
        *,
        period_key: str | None = None,
        now: datetime,
    ) -> PeriodForm:
        if not origin.requires_admin:
            raise NavigationUnavailable()
        identifier = draft_store.KEY.validate_python(key)
        period = draft_store.KEY.validate_python(period_key) if period_key is not None else None
        form_id, expires = uuid4().hex, min(now + timedelta(hours=1), origin.expires_at)

        async def build(connection: aiosqlite.Connection) -> Target[PeriodForm]:
            await require_current(connection, origin, now=now)
            values = await store.initial_values(connection, identifier, expected_revision, period)
            await connection.execute(
                "INSERT INTO catalog_period_forms(id,actor_id,origin_token,offer_key,period_key,"
                "base_revision,creating,values_json,expires_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    form_id,
                    origin.actor_id,
                    origin.token,
                    identifier,
                    period or "period_" + form_id,
                    expected_revision,
                    period is None,
                    values.model_dump_json(),
                    to_timestamp(expires),
                ),
            )
            form = await store.find(connection, form_id, origin.actor_id, to_timestamp(now))
            return Target(form_id, False, expires, form)

        _, form = await self.inputs.begin(origin.actor_id, FEATURE, update_id, build, now=now)
        return form

    async def select(
        self,
        form_id: str,
        actor_id: int,
        revision: int,
        update_id: int,
        selected: PeriodField,
        *,
        now: datetime,
    ) -> PeriodForm:
        if not isinstance(selected, PeriodField):
            raise PeriodEditUnavailable()

        async def change(connection: aiosqlite.Connection, form: PeriodForm) -> Change[PeriodForm]:
            if selected == PeriodField.RESET_DAYS and not form.values.auto_reset:
                raise PeriodEditUnavailable()
            return Change(await store.stage(connection, form, form.values, selected, now=now), True)

        return await self.sessions.change(form_id, actor_id, revision, update_id, change, now)

    async def capture(
        self,
        context: InputContext,
        text: str | None,
        update_id: int,
        *,
        now: datetime,
    ) -> PeriodCapture:
        if context.feature != FEATURE:
            raise PeriodEditUnavailable()

        async def accept(
            connection: aiosqlite.Connection, own: InputContext
        ) -> Change[PeriodCapture]:
            form = await store.find(connection, own.reference, own.actor_id, to_timestamp(now))
            if form.selected is None:
                raise PeriodEditUnavailable()
            try:
                if text is None:
                    raise ValueError("A period field requires text")
                values = form.values.capture(form.selected, text)
            except ValueError:
                return Change(PeriodCapture(None, True), True)
            return Change(
                PeriodCapture(await store.stage(connection, form, values, now=now)), False
            )

        return await self.inputs.change(context, update_id, accept, now=now, require_input=True)

    async def stage(
        self,
        form_id: str,
        actor_id: int,
        revision: int,
        update_id: int,
        transform: Callable[[PeriodValues], PeriodValues],
        *,
        now: datetime,
    ) -> PeriodForm:
        async def change(connection: aiosqlite.Connection, form: PeriodForm) -> Change[PeriodForm]:
            return Change(
                await store.stage(connection, form, transform(form.values), now=now), False
            )

        return await self.sessions.change(form_id, actor_id, revision, update_id, change, now)

    async def save(
        self,
        form_id: str,
        actor_id: int,
        revision: int,
        update_id: int,
        *,
        now: datetime,
    ) -> str:
        async def commit(connection: aiosqlite.Connection, form: PeriodForm) -> str:
            return await store.save(connection, form, now)

        return await self.sessions.save(form_id, actor_id, revision, update_id, commit, now=now)

    async def cancel(
        self,
        form_id: str,
        actor_id: int,
        revision: int,
        update_id: int,
        *,
        now: datetime,
    ) -> None:
        async def discard(connection: aiosqlite.Connection, form: PeriodForm) -> None:
            await connection.execute(
                "UPDATE catalog_period_forms SET phase='cancelled',revision=revision+1 WHERE id=?",
                (form.id,),
            )

        await self.sessions.cancel(form_id, actor_id, revision, update_id, discard, now=now)
