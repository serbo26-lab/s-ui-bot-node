"""Reserve locally and claim once; a started native request is never resent."""

import json
from dataclasses import replace
from datetime import datetime

import aiosqlite

from sui_bot.features import store as features
from sui_bot.features.models import Feature
from sui_bot.identifiers import SQLITE_INTEGER_MAX
from sui_bot.integrations.panel.native.creation import NewClient
from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.restrictions.admission import require_open
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.trials import basis
from sui_bot.trials.history_store import ending
from sui_bot.trials.models import Grant, Phase, TrialSettings, TrialUnavailable

GRANTS = (
    "SELECT g.*,i.created_at AS native_created_at FROM trial_grants g "
    "LEFT JOIN issued_trial_identity i ON i.grant_id=g.id "
)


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
    *,
    excluding: str | None = None,
) -> Grant | None:
    # Historical readers can inspect pre-62 grants without adopting a live card.
    async with connection.execute("SELECT 1 FROM schema_migrations WHERE version=62") as cursor:
        projection = (
            GRANTS
            if await cursor.fetchone()
            else "SELECT g.*,NULL AS native_created_at FROM trial_grants g "
        )
    async with connection.execute(
        projection + "WHERE g.telegram_id=? AND (? IS NULL OR g.id<>?) "
        "ORDER BY g.sequence DESC LIMIT 1",
        (telegram_id, excluding, excluding),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    if row["panel_key"] != panel_key:
        raise TrialUnavailable()
    return decode(row)


def decode(row: aiosqlite.Row) -> Grant:
    return Grant(
        row["id"],
        row["telegram_id"],
        Phase(row["phase"]),
        NewClient.model_validate_json(row["target_json"]),
        row["source_json"],
        row["client_id"],
        row["created_at"],
        row["sequence"],
        row["native_created_at"],
    )


async def history_allows(
    connection: aiosqlite.Connection,
    telegram_id: int,
    panel_key: str,
    config: TrialSettings,
    now: int,
    *,
    excluding: str | None = None,
) -> bool:
    previous = await latest(connection, telegram_id, panel_key, excluding=excluding)
    if previous is None:
        return True
    if previous.phase != Phase.ISSUED or not config.repeat_enabled:
        return False
    finished = await ending(connection, previous.id)
    return (
        finished is not None
        and now - to_timestamp(finished.finished_at) >= config.cooldown_days * 86_400_000_000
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
    # Caller holds BEGIN IMMEDIATE. Completion, current repeat policy and the
    # new reservation are checked atomically; native absence is checked outside.
    await require_open(connection, telegram_id)
    if not await history_allows(
        connection, telegram_id, panel_key, await settings(connection), created_at
    ):
        raise TrialUnavailable()
    async with connection.execute("SELECT COALESCE(MAX(sequence),0) FROM trial_grants") as cursor:
        row = await cursor.fetchone()
    if row is None or row[0] == SQLITE_INTEGER_MAX:
        raise TrialUnavailable()
    sequence = row[0] + 1
    await connection.execute(
        "INSERT INTO trial_grants(id,telegram_id,panel_key,phase,target_json,"
        "source_json,created_at,sequence) "
        "VALUES(?,?,?,'reserved',?,?,?,?)",
        (
            grant_id,
            telegram_id,
            panel_key,
            target.model_dump_json(by_alias=True),
            selected_source,
            created_at,
            sequence,
        ),
    )
    return Grant(
        grant_id, telegram_id, Phase.RESERVED, target, selected_source, None, created_at, sequence
    )


async def awaiting_endings(
    connection: aiosqlite.Connection,
    panel_key: str,
    after: int,
    limit: int = 32,
) -> tuple[Grant, ...]:
    async with connection.execute(
        GRANTS + "LEFT JOIN trial_endings e ON e.grant_id=g.id "
        "WHERE g.panel_key=? AND g.phase='issued' AND e.grant_id IS NULL AND g.sequence>? "
        "ORDER BY g.sequence LIMIT ?",
        (panel_key, after, limit),
    ) as cursor:
        return tuple(decode(row) for row in await cursor.fetchall())


async def claim(connection: aiosqlite.Connection, grant: Grant) -> bool:
    await require_open(connection, grant.telegram_id)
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


async def result(
    connection: aiosqlite.Connection,
    grant: Grant,
    card: NativeClientSummary | None,
    *,
    at: datetime,
) -> bool:
    cursor = await connection.execute(
        "UPDATE trial_grants SET phase=?,client_id=?,issued_at=? WHERE id=? "
        "AND phase IN ('started','recovery')",
        (
            Phase.ISSUED if card is not None else Phase.RECOVERY,
            card.id if card is not None else None,
            to_timestamp(at) if card is not None else None,
            grant.id,
        ),
    )
    if cursor.rowcount and card is not None:
        await connection.execute(
            "INSERT INTO issued_trial_identity VALUES(?,?)", (grant.id, card.created_at)
        )
        return True
    return False
