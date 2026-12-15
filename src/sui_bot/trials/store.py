"""Reserve locally and claim once; a started native request is never resent."""

import json
from dataclasses import replace

import aiosqlite

from sui_bot.features import store as features
from sui_bot.features.models import Feature
from sui_bot.integrations.panel.native.creation import NewClient
from sui_bot.trials import basis
from sui_bot.trials.models import Grant, Phase, TrialSettings, TrialUnavailable


async def settings(connection: aiosqlite.Connection) -> TrialSettings:
    async with connection.execute("SELECT * FROM trial_settings WHERE singleton=1") as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise TrialUnavailable()
    return TrialSettings(
        revision=row["revision"],
        duration_days=row["duration_days"],
        retention_days=row["retention_days"],
        repeat_enabled=bool(row["repeat_enabled"]),
        cooldown_days=row["cooldown_days"],
    )


async def source(
    connection: aiosqlite.Connection,
    panel_key: str,
) -> tuple[TrialSettings, basis.Basis]:
    if not (await features.snapshot(connection)).enabled(Feature.TRIAL):
        raise TrialUnavailable()
    return await settings(connection), await basis.select(connection, panel_key)


def source_json(config: TrialSettings, selected: basis.Basis) -> str:
    return json.dumps(
        {
            "settings": config.model_dump(),
            "offer": selected.offer.key,
            "offer_revision": selected.offer.revision,
            "period": selected.period.key,
            "period_revision": selected.period.revision,
            "terms": selected.period.terms.model_dump(),
            "group": selected.binding.group_name,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


async def latest(
    connection: aiosqlite.Connection,
    telegram_id: int,
    panel_key: str,
) -> Grant | None:
    async with connection.execute(
        "SELECT * FROM trial_grants WHERE telegram_id=? ORDER BY created_at DESC,id LIMIT 1",
        (telegram_id,),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    if row["panel_key"] != panel_key:
        raise TrialUnavailable()
    return Grant(
        row["id"],
        telegram_id,
        Phase(row["phase"]),
        NewClient.model_validate_json(row["target_json"]),
        row["source_json"],
        row["client_id"],
        row["created_at"],
    )


async def reserve(
    connection: aiosqlite.Connection,
    telegram_id: int,
    panel_key: str,
    grant_id: str,
    target: NewClient,
    selected_source: str,
    created_at: int,
) -> Grant:
    # Caller holds BEGIN IMMEDIATE. History survives native deletion; repeat
    # issuance needs actual lifecycle completion and is not inferred here.
    if await latest(connection, telegram_id, panel_key) is not None:
        raise TrialUnavailable()
    await connection.execute(
        "INSERT INTO trial_grants(id,telegram_id,panel_key,phase,target_json,"
        "source_json,created_at) "
        "VALUES(?,?,?,'reserved',?,?,?)",
        (
            grant_id,
            telegram_id,
            panel_key,
            target.model_dump_json(by_alias=True),
            selected_source,
            created_at,
        ),
    )
    return Grant(grant_id, telegram_id, Phase.RESERVED, target, selected_source, None, created_at)


async def claim(connection: aiosqlite.Connection, grant: Grant) -> bool:
    cursor = await connection.execute(
        "UPDATE trial_grants SET phase='started' WHERE id=? AND phase='reserved' "
        "AND source_json=? AND target_json=?",
        (grant.id, grant.source, grant.target.model_dump_json(by_alias=True)),
    )
    return cursor.rowcount == 1


async def refresh_reserved(
    connection: aiosqlite.Connection,
    grant: Grant,
    target: NewClient,
    selected_source: str,
) -> Grant | None:
    cursor = await connection.execute(
        "UPDATE trial_grants SET target_json=?,source_json=? WHERE id=? AND phase='reserved' "
        "AND source_json=? AND target_json=?",
        (
            target.model_dump_json(by_alias=True),
            selected_source,
            grant.id,
            grant.source,
            grant.target.model_dump_json(by_alias=True),
        ),
    )
    return replace(grant, target=target, source=selected_source) if cursor.rowcount == 1 else None


async def result(connection: aiosqlite.Connection, grant: Grant, client_id: int | None) -> None:
    await connection.execute(
        "UPDATE trial_grants SET phase=?,client_id=? WHERE id=? "
        "AND phase IN ('started','recovery')",
        (Phase.ISSUED if client_id is not None else Phase.RECOVERY, client_id, grant.id),
    )
