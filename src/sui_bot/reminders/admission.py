"""Serialize manual/automatic decisions through the existing immutable delivery receipts."""

from dataclasses import dataclass
from datetime import datetime

import aiosqlite

from sui_bot.content import store as content
from sui_bot.content.store import ContentSnapshot
from sui_bot.navigation.models import View
from sui_bot.reminders.fields import encode_policy
from sui_bot.reminders.models import SCOPE, QueueItem
from sui_bot.reminders.outgoing import Generation, NoticeUnavailable, item_from, item_json
from sui_bot.reminders.settings import SettingsSnapshot, snapshot
from sui_bot.storage.timestamps import from_timestamp, to_timestamp
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.store import MAX_ATTEMPTS


def generation_from(row: aiosqlite.Row) -> Generation:
    return Generation(
        row["id"],
        row["reference"],
        row["generation"],
        item_from(row["item_json"]),
        row["policy_json"],
        row["template_key"],
        row["template_revision"],
        row["view_token"],
        row["send_job"],
        row["controls_job"],
        from_timestamp(row["prepared_at"]),
        row["invalidated_at"] is not None,
    )


async def by_job(connection: aiosqlite.Connection, job_id: str) -> Generation:
    async with connection.execute(
        "SELECT * FROM reminder_generations WHERE send_job=? OR controls_job=?", (job_id, job_id)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise NoticeUnavailable()
    return generation_from(row)


async def latest(connection: aiosqlite.Connection, reference: str) -> Generation | None:
    async with connection.execute(
        "SELECT * FROM reminder_generations WHERE reference=? ORDER BY generation DESC LIMIT 1",
        (reference,),
    ) as cursor:
        row = await cursor.fetchone()
    return generation_from(row) if row is not None else None


@dataclass(frozen=True)
class UnsentBudget:
    attempts: int
    not_before: int


async def unsent_budget(connection: aiosqlite.Connection, job_id: str) -> UnsentBudget | None:
    async with connection.execute(
        "SELECT phase,attempts,outcome_code,not_before FROM telegram_delivery_steps "
        "WHERE job_id=? ORDER BY ordinal",
        (job_id,),
    ) as cursor:
        steps = await cursor.fetchall()
    if not steps:
        return None
    for row in steps:
        # A ready retry can only follow no I/O, a known 429 or a released
        # preflight. Unknown/partial/claimed/terminal API results never qualify.
        if row["phase"] == "ready":
            if row["attempts"] and row["outcome_code"] not in {
                "rate_limited",
                "access_check_error",
            }:
                return None
        elif row["phase"] != "failed" or row["outcome_code"] != "access_revoked":
            return None
    return UnsentBudget(
        sum(row["attempts"] for row in steps), max(row["not_before"] for row in steps)
    )


async def invalidate(
    connection: aiosqlite.Connection, generation: Generation, now: datetime
) -> bool:
    if generation.invalidated:
        return True
    budget = await unsent_budget(connection, generation.send_job)
    if budget is None:
        return False
    await store.discard_unstarted(connection, generation.send_job, "access_revoked")
    await connection.execute(
        "UPDATE reminder_generations SET invalidated_at=?,invalidation_code='stale_observation' "
        "WHERE id=? AND invalidated_at IS NULL",
        (to_timestamp(now), generation.id),
    )
    return True


async def require_preparation(
    connection: aiosqlite.Connection,
    item: QueueItem,
    settings: SettingsSnapshot,
    template: ContentSnapshot,
    view: View,
    requests: list[tuple[str, str]],
    now: datetime,
) -> None:
    if (
        await snapshot(connection) != settings
        or await content.snapshot(connection, template.key) != template
    ):
        raise NoticeUnavailable()
    if view.actor_id != item.target.telegram_id or view.requires_admin or not requests:
        raise NoticeUnavailable()
    # This fresh, inert context was created through the shared navigation API.
    # It must still be owned and valid; it is not yet a current bound message.
    async with connection.execute(
        "SELECT 1 FROM navigation_views WHERE token=? AND actor_id=? AND message_id IS NULL "
        "AND requires_admin=0 AND closed_at IS NULL AND expires_at>?",
        (view.token, view.actor_id, to_timestamp(now)),
    ) as cursor:
        if await cursor.fetchone() is None:
            raise NoticeUnavailable()


async def imported(connection: aiosqlite.Connection, item: QueueItem) -> bool:
    async with connection.execute(
        "SELECT 1 FROM historical_reminder_marks WHERE reference=?", (item.reference,)
    ) as cur:
        return bool(await cur.fetchone())


async def fixed_receipt(connection: aiosqlite.Connection, item: QueueItem) -> bool:
    # Preserve any existing fixed-reference receipt, including imported v2
    # work; a new generation must not bypass a prior delivered/uncertain job.
    async with connection.execute(
        "SELECT id FROM telegram_delivery_jobs WHERE scope=? AND reference=?",
        (SCOPE, item.reference),
    ) as cursor:
        return await cursor.fetchone() is not None


async def admit(
    connection: aiosqlite.Connection,
    item: QueueItem,
    settings: SettingsSnapshot,
    template: ContentSnapshot,
    view: View,
    markup: str,
    requests: list[tuple[str, str]],
    now: datetime,
) -> Generation | None:
    await require_preparation(connection, item, settings, template, view, requests, now)
    if await imported(connection, item):
        return None
    old = await latest(connection, item.reference)
    number, budget = 1, UnsentBudget(0, to_timestamp(now))
    if old is not None:
        old_job = await store.recover(connection, old.send_job, now)
        if not old.invalidated:
            return old if old_job.phase == "ready" else None
        prior_budget = await unsent_budget(connection, old.send_job)
        if prior_budget is None or prior_budget.attempts >= MAX_ATTEMPTS:
            return None
        budget = prior_budget
        number = old.sequence + 1
    elif await fixed_receipt(connection, item):
        return None
    job = await store.enqueue(
        connection, SCOPE, item.reference + ":" + str(number), view.actor_id, requests, now
    )
    outcome_code = "rate_limited" if budget.attempts else None
    if budget.attempts or budget.not_before > to_timestamp(now):
        await connection.execute(
            "UPDATE telegram_delivery_steps SET attempts=?,not_before=?,outcome_code=? "
            "WHERE job_id=? AND ordinal=0",
            (
                budget.attempts,
                max(budget.not_before, to_timestamp(now)),
                outcome_code,
                job.id,
            ),
        )
    async with connection.execute(
        "INSERT INTO reminder_generations(reference,generation,item_json,policy_json,template_key,"
        "template_revision,view_token,markup_json,send_job,prepared_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            item.reference,
            number,
            item_json(item),
            encode_policy(settings.policy),
            template.key,
            template.revision,
            view.token,
            markup,
            job.id,
            to_timestamp(now),
        ),
    ) as cursor:
        identifier = cursor.lastrowid
    assert identifier is not None
    return await by_job(connection, job.id)
