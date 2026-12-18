"""Period form reads and mutations use the caller's input transaction."""

import re
from datetime import datetime

import aiosqlite

from sui_bot.catalog import draft_store, rows
from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable
from sui_bot.catalog.periods.models import PeriodEditUnavailable, PeriodForm
from sui_bot.catalog.periods.values import PeriodField, PeriodValues
from sui_bot.identifiers import positive
from sui_bot.interaction.models import InputContext
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


async def find(
    connection: aiosqlite.Connection, form_id: str, actor_id: int, timestamp: int
) -> PeriodForm:
    positive(actor_id)
    if not re.fullmatch(r"[0-9a-f]{32}", form_id):
        raise PeriodEditUnavailable()
    async with connection.execute(
        "SELECT * FROM catalog_period_forms WHERE id=? AND actor_id=? AND "
        "(phase='saved' OR (phase='editing' AND expires_at>?))",
        (form_id, actor_id, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise PeriodEditUnavailable()
    return PeriodForm(
        row["id"],
        row["actor_id"],
        row["origin_token"],
        row["offer_key"],
        row["period_key"],
        row["base_revision"],
        bool(row["creating"]),
        row["revision"],
        row["phase"],
        PeriodField(row["selected"]) if row["selected"] else None,
        PeriodValues.model_validate_json(row["values_json"]),
        from_timestamp(row["expires_at"]),
        row["saved_from_revision"],
    )


async def initial_values(
    connection: aiosqlite.Connection, key: str, revision: int, period_key: str | None
) -> PeriodValues:
    positive(revision)
    row = await draft_store.require_offer(connection, key)
    if row["revision"] != revision:
        raise CatalogConflict()
    if period_key is None:
        return PeriodValues()
    async with connection.execute(
        "SELECT * FROM catalog_periods WHERE offer_key=? AND key=?", (key, period_key)
    ) as cursor:
        stored = await cursor.fetchone()
    if stored is None:
        raise CatalogUnavailable()
    return PeriodValues.from_period(rows.period(stored))


async def stage(
    connection: aiosqlite.Connection,
    form: PeriodForm,
    values: PeriodValues,
    selected: PeriodField | None = None,
    *,
    now: datetime,
) -> PeriodForm:
    await connection.execute(
        "UPDATE catalog_period_forms SET values_json=?,selected=?,revision=revision+1 WHERE id=?",
        (values.model_dump_json(), selected, form.id),
    )
    return await find(connection, form.id, form.actor_id, to_timestamp(now))


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await connection.execute(
        "UPDATE catalog_period_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase='editing'",
        (context.reference, context.actor_id),
    )


async def save(connection: aiosqlite.Connection, form: PeriodForm, now: datetime) -> str:
    if form.selected is not None:
        raise PeriodEditUnavailable()
    terms = form.values.terms()
    if form.creating:
        await draft_store.add_period(
            connection,
            form.offer_key,
            form.period_key,
            terms,
            expected_revision=form.base_revision,
            now=now,
            enabled=form.values.enabled,
        )
    else:
        await draft_store.edit_period(
            connection,
            form.offer_key,
            form.period_key,
            terms,
            expected_revision=form.base_revision,
            now=now,
            enabled=form.values.enabled,
        )
    await connection.execute(
        "UPDATE catalog_period_forms SET phase='saved',saved_from_revision=revision,"
        "revision=revision+1,selected=NULL WHERE id=?",
        (form.id,),
    )
    return form.period_key
