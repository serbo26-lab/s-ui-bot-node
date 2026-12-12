"""Recipient resolution and frozen notice plans commit atomically before Telegram I/O."""

import asyncio
import json
from dataclasses import replace
from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.content.models import Entity, RichText
from sui_bot.navigation.models import ViewState
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.models import Actor, Payload
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.support.notices.models import (
    ADMIN_NOTICE,
    NOTICE,
    Intent,
    NoticeUnavailable,
    PreparedNotice,
)
from sui_bot.telegram.support.notices.repository import NoticeRepository
from tests.test_support_publication import NOW
from tests.test_support_publication import publication as publication


async def prepare(backend, intent, actor=900, *, administrative=True):
    screen = Screen(
        RichText("Synthetic notification"),
        RichText("Complete body", (Entity("bold", 0, 8),)),
        ViewState(
            route=ADMIN_NOTICE if administrative else NOTICE,
            params={"ticket_id": intent.ticket_id},
            actions={"open": {}},
        ),
        ((ScreenButton("Open synthetic ticket", "open"),),),
    )
    view = await backend.publisher.prepare(
        actor,
        screen,
        now=NOW,
        requires_admin=administrative,
        administrator=administrative,
    )
    return PreparedNotice(view, screen)


async def scalar(database, query):
    async with database.connect() as connection, connection.execute(query) as cursor:
        return (await cursor.fetchone())[0]


async def test_resolution_freezes_all_recipients_once_without_sending_or_binding_controls(
    publication,
):
    repo = NoticeRepository(publication.database)
    (intent,) = await repo.unresolved()
    assert intent.audience == "administrators"
    plans = tuple([await prepare(publication, intent, actor) for actor in (900, 901)])
    first, replay = await asyncio.gather(
        repo.resolve(intent, plans, now=NOW),
        repo.resolve(intent, plans, now=NOW),
    )
    assert first == replay
    assert len(first) == 2
    assert all(row.phase == "queued" for row in first)
    assert all(row.message_id is None for row in first)
    assert await repo.unresolved() == ()
    assert await scalar(publication.database, "SELECT COUNT(*) FROM telegram_delivery_jobs") == 2
    assert await scalar(publication.database, "SELECT COUNT(*) FROM navigation_messages") == 0
    assert publication.bot.await_count == 0
    async with (
        publication.database.connect() as connection,
        connection.execute(
            "SELECT request_json FROM telegram_delivery_steps ORDER BY job_id"
        ) as cursor,
    ):
        requests = [json.loads(row[0]) for row in await cursor.fetchall()]
    assert all(not row.get("reply_markup") for row in requests)
    assert all("Complete body" in row["text"] for row in requests)
    assert all(row["entities"][-1]["type"] == "bold" for row in requests)


async def test_an_empty_audience_is_resolved_without_later_backfilling_new_administrators(
    publication,
):
    repo = NoticeRepository(publication.database)
    (intent,) = await repo.unresolved()
    assert await repo.resolve(intent, (), now=NOW) == ()
    later = await prepare(publication, intent)
    assert await repo.resolve(intent, (later,), now=NOW + timedelta(days=1)) == ()
    assert await scalar(publication.database, "SELECT COUNT(*) FROM telegram_delivery_jobs") == 0


async def test_public_admin_answer_targets_owner_and_auto_close_remains_owner_only(publication):
    repo = NoticeRepository(publication.database)
    await publication.support.reply(
        Actor(900, True),
        publication.receipt.ticket_id,
        Payload(RichText("Public answer")),
        source_key="answer",
        now=NOW,
    )
    answer = (await repo.unresolved())[-1]
    assert answer.audience == "owner"
    plan = await prepare(publication, answer, actor=100, administrative=False)
    (row,) = await repo.resolve(answer, (plan,), now=NOW)
    assert row.actor_id == 100
    assert not row.requires_admin
    await publication.support.auto_close(now=NOW + timedelta(hours=48))
    closure = (await repo.unresolved())[-1]
    assert closure.kind == "auto_close"
    assert closure.audience == "owner"
    wrong = await prepare(publication, closure, actor=900)
    with pytest.raises(NoticeUnavailable):
        await repo.resolve(closure, (wrong,), now=NOW)


@pytest.mark.parametrize("wrong", ["sender", "owner", "scope", "ticket", "duplicate"])
async def test_invalid_recipient_plans_roll_back_the_resolution_and_all_jobs(publication, wrong):
    repo = NoticeRepository(publication.database)
    (intent,) = await repo.unresolved()
    plan = await prepare(publication, intent)
    if wrong == "sender":
        plan = await prepare(publication, intent, actor=100)
    elif wrong == "owner":
        await publication.support.reply(
            Actor(900, True),
            intent.ticket_id,
            Payload(RichText("Answer")),
            source_key="answer",
            now=NOW,
        )
        intent = (await repo.unresolved())[-1]
        plan = await prepare(publication, intent, actor=200, administrative=False)
    elif wrong == "scope":
        plan = await prepare(publication, intent, administrative=False)
    elif wrong == "ticket":
        state = ViewState(route=ADMIN_NOTICE, params={"ticket_id": 999}, actions={"open": {}})
        plan = PreparedNotice(replace(plan.view, state=state), replace(plan.screen, state=state))
    plans = (plan, plan) if wrong == "duplicate" else (plan,)
    with pytest.raises(NoticeUnavailable):
        await repo.resolve(intent, plans, now=NOW)
    assert (
        await scalar(publication.database, "SELECT COUNT(*) FROM support_notice_resolutions") == 0
    )
    assert await scalar(publication.database, "SELECT COUNT(*) FROM telegram_delivery_jobs") == 0


async def test_forged_intent_data_and_forged_context_state_cannot_resolve_another_ticket(
    publication,
):
    repo = NoticeRepository(publication.database)
    (intent,) = await repo.unresolved()
    plan = await prepare(publication, intent)
    forged: Intent = replace(intent, owner_id=200)
    with pytest.raises(NoticeUnavailable):
        await repo.resolve(forged, (plan,), now=NOW)
    other_state = ViewState(
        route=ADMIN_NOTICE, params={"ticket_id": intent.ticket_id}, actions={"unexpected": {}}
    )
    changed = PreparedNotice(
        replace(plan.view, state=other_state), replace(plan.screen, state=other_state)
    )
    with pytest.raises(NoticeUnavailable):
        await repo.resolve(intent, (changed,), now=NOW)
    assert (
        await scalar(publication.database, "SELECT COUNT(*) FROM support_notice_resolutions") == 0
    )


async def test_expired_prepared_context_and_oversized_copy_cannot_publish_partial_plans(
    publication,
):
    repo = NoticeRepository(publication.database)
    (intent,) = await repo.unresolved()
    plan = await prepare(publication, intent)
    expired = NOW + timedelta(days=8)
    with pytest.raises(NoticeUnavailable):
        await repo.resolve(intent, (plan,), now=expired)
    large = PreparedNotice(plan.view, replace(plan.screen, body=RichText("X" * 4096)))
    with pytest.raises(ValueError):
        await repo.resolve(intent, (large,), now=NOW)
    assert await scalar(publication.database, "SELECT COUNT(*) FROM telegram_delivery_jobs") == 0


async def test_storage_failure_after_enqueue_rolls_back_recipient_job_and_resolution(publication):
    repo = NoticeRepository(publication.database)
    (intent,) = await repo.unresolved()
    plan = await prepare(publication, intent)
    async with publication.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_notice BEFORE INSERT ON support_notices "
            "BEGIN SELECT RAISE(ABORT,'Synthetic persistence failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError):
        await repo.resolve(intent, (plan,), now=NOW)
    assert await scalar(publication.database, "SELECT COUNT(*) FROM telegram_delivery_jobs") == 0
    assert (
        await scalar(publication.database, "SELECT COUNT(*) FROM support_notice_resolutions") == 0
    )


async def test_private_notes_do_not_create_more_resolvable_counterpart_intents(publication):
    repo = NoticeRepository(publication.database)
    before = await repo.unresolved()
    await publication.support.reply(
        Actor(900, True),
        publication.receipt.ticket_id,
        Payload(RichText("Internal only")),
        source_key="private-note",
        note=True,
        now=NOW,
    )
    assert await repo.unresolved() == before


async def test_more_than_one_batch_of_delayed_notices_cannot_hide_a_later_ready_recipient(
    publication,
):
    repo = NoticeRepository(publication.database)
    latest = None
    for index in range(34):
        if index:
            await publication.support.reply(
                Actor(100),
                publication.receipt.ticket_id,
                Payload(RichText("Another public message")),
                source_key=f"notice-{index}",
                now=NOW,
            )
        (intent,) = await repo.unresolved()
        plan = await prepare(publication, intent)
        (latest,) = await repo.resolve(intent, (plan,), now=NOW)
        if index < 33:
            async with publication.database.transaction() as connection:
                await connection.execute(
                    "UPDATE telegram_delivery_steps SET not_before=? WHERE job_id=?",
                    (to_timestamp(NOW + timedelta(days=1)), latest.send_job),
                )
    assert [row.id for row in await repo.pending(now=NOW, limit=1)] == [latest.id]
    assert await repo.get(latest.id) == latest
    with pytest.raises(NoticeUnavailable):
        await repo.get(latest.id + 1)


@pytest.mark.parametrize("limit", [True, 0, 129])
async def test_notice_query_bounds_reject_invalid_values(publication, limit):
    repo = NoticeRepository(publication.database)
    with pytest.raises(ValueError):
        await repo.unresolved(limit=limit)
    with pytest.raises(ValueError):
        await repo.pending(now=NOW, limit=limit)
