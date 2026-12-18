"""Shared native observations and durable receipts prevent duplicate reminder sends."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import SendMessage

from sui_bot.content.models import RichText
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.reminders import admission
from sui_bot.reminders.models import Kind, Observation, Policy, Target
from sui_bot.reminders.queue import ReminderQueue
from sui_bot.reminders.runs import request
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.reminders.sending import ReminderDeliveries
from sui_bot.telegram.screens import ScreenPublisher
from tests.support.telegram_app import create_harness
from tests.trial_fixtures import NOW


@pytest.fixture
async def sending(tmp_path):
    app = await create_harness(tmp_path)
    clock = SimpleNamespace(now=NOW)
    target = Target(
        "example",
        10,
        1,
        Kind.PAID,
        "Example subscription",
        "Example tariff",
        int(NOW.timestamp()) + 600,
    )
    source = SimpleNamespace(
        observe=AsyncMock(return_value=Observation(NOW, (target,), frozenset({1})))
    )
    allowed = AsyncMock(return_value=True)
    service = ReminderDeliveries(
        app.database,
        ReminderQueue(source, app.database),
        ScreenPublisher(app.bot, NavigationRepository(app.database)),
        allowed,
        clock=lambda: clock.now,
    )
    yield SimpleNamespace(
        app=app, service=service, clock=clock, source=source, allowed=allowed, target=target
    )
    await app.bot.session.close()


async def pending(sending):
    runs = sending.service.runs
    await runs.automatic(now=sending.clock.now)
    claim = await runs.claim(now=sending.clock.now)
    items = (await sending.service.queue.read(Policy(), now=sending.clock.now)).rows
    assert claim is not None
    return await sending.service.prepare(items[0], claim), claim


async def steps(sending, job_id):
    async with (
        sending.app.database.connect() as connection,
        connection.execute(
            "SELECT * FROM telegram_delivery_steps WHERE job_id=? ORDER BY ordinal", (job_id,)
        ) as cursor,
    ):
        return list(await cursor.fetchall())


async def test_two_passes_and_restart_do_not_send_a_confirmed_stage_twice(sending):
    await sending.service.tick()
    async with sending.app.database.connect() as connection:
        generation = await admission.latest(
            connection, (await sending.service.observation())[1][0].reference
        )
    assert (await sending.service.repository.get(generation.send_job)).phase == "done"
    assert (await sending.service.repository.get(generation.controls_job)).phase == "done"
    assert (
        len([call for call in sending.app.session.calls if call.__api_method__ == "sendMessage"])
        == 1
    )
    sending.clock.now += timedelta(minutes=1)
    restarted = ReminderDeliveries(
        sending.app.database,
        sending.service.queue,
        sending.service.publisher,
        sending.allowed,
        clock=lambda: sending.clock.now,
    )
    await restarted.tick()
    assert (
        len([call for call in sending.app.session.calls if call.__api_method__ == "sendMessage"])
        == 1
    )
    assert (await restarted.queue.read(Policy(), now=sending.clock.now)).rows == ()


async def test_concurrent_passes_share_one_claim_and_one_admission(sending):
    await asyncio.gather(sending.service.tick(), sending.service.tick())
    async with (
        sending.app.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM reminder_generations") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 1
    assert (
        len([call for call in sending.app.session.calls if call.__api_method__ == "sendMessage"])
        == 1
    )


async def test_unknown_telegram_outcome_remains_deduplicated_after_restart(sending, monkeypatch):
    generation, _ = await pending(sending)
    error = TelegramNetworkError(
        method=SendMessage(chat_id=1, text="Example"), message="Synthetic timeout"
    )
    send = AsyncMock(side_effect=error)
    monkeypatch.setattr(sending.app.session, "make_request", send)
    await sending.service.advance(generation)
    assert (await sending.service.repository.get(generation.send_job)).phase == "ambiguous"
    sending.clock.now += timedelta(minutes=1)
    await sending.service.tick()
    assert send.await_count == 1
    async with sending.app.database.connect() as connection:
        assert (await admission.latest(connection, generation.reference)).id == generation.id


async def test_failed_native_observation_refunds_preflight_without_fabricating_success(sending):
    generation, _ = await pending(sending)
    original = sending.service.eligible
    counter = 0

    async def failing(job):
        nonlocal counter
        counter += 1
        if counter == 2:
            raise RuntimeError("Synthetic native observation failure")
        return await original(job)

    sending.service.runner.eligible = failing
    with pytest.raises(RuntimeError, match="Synthetic native observation failure"):
        await sending.service.advance(generation)
    assert (await steps(sending, generation.send_job))[0]["attempts"] == 0
    assert (await sending.service.repository.get(generation.send_job)).phase == "ready"
    assert not sending.app.session.calls


@pytest.mark.parametrize("change", ["expiry", "owner", "policy", "template", "elapsed", "revoked"])
async def test_stale_unsent_decision_is_invalidated_and_never_sent(sending, change):
    generation, _ = await pending(sending)
    if change in {"expiry", "owner"}:
        values = {"expiry": sending.target.expiry + 1} if change == "expiry" else {"telegram_id": 2}
        sending.source.observe.return_value = Observation(
            NOW, (replace(sending.target, **values),), frozenset()
        )
    elif change == "policy":
        async with sending.app.database.transaction() as connection:
            await connection.execute("UPDATE reminder_settings SET paid_enabled=0,revision=2")
    elif change == "template":
        current = await sending.service.content.snapshot(generation.template_key)
        await sending.service.content.update(
            current.key,
            replace(current.value, text="Changed notice", entities=()),
            expected_revision=current.revision,
        )
    elif change == "elapsed":
        sending.clock.now += timedelta(minutes=1)
    else:
        sending.allowed.return_value = False
    await sending.service.advance(generation)
    assert not sending.app.session.calls
    async with sending.app.database.connect() as connection:
        invalidated = await admission.latest(connection, generation.reference)
    assert invalidated.invalidated
    assert (await sending.service.repository.get(generation.send_job)).phase == "failed"


async def test_proven_unsent_policy_roundtrip_admits_new_generation_but_success_never_reopens(
    sending,
):
    original, claim = await pending(sending)
    async with sending.app.database.transaction() as connection:
        await connection.execute("UPDATE reminder_settings SET paid_enabled=0,revision=2")
    await sending.service.advance(original)
    async with sending.app.database.transaction() as connection:
        await connection.execute("UPDATE reminder_settings SET paid_enabled=1,revision=3")
    item = (await sending.service.observation())[1][0]
    replacement = await sending.service.prepare(item, claim)
    assert replacement.sequence == 2
    await sending.service.advance(replacement)
    assert (await sending.service.repository.get(replacement.send_job)).phase == "done"
    assert await sending.service.prepare(item, claim) is None
    assert (
        len([call for call in sending.app.session.calls if call.__api_method__ == "sendMessage"])
        == 1
    )


async def test_rate_limit_budget_and_delay_survive_stale_payload_replacement(sending, monkeypatch):
    generation, claim = await pending(sending)
    error = TelegramRetryAfter(
        method=SendMessage(chat_id=1, text="Example"),
        retry_after=120,
        message="Synthetic rate limit",
    )
    send = AsyncMock(side_effect=error)
    monkeypatch.setattr(sending.app.session, "make_request", send)
    await sending.service.advance(generation)
    sending.clock.now += timedelta(minutes=1)
    await sending.service.advance(generation)
    item = (await sending.service.observation())[1][0]
    replacement = await sending.service.prepare(item, claim)
    step = (await steps(sending, replacement.send_job))[0]
    assert step["attempts"] == 1
    assert step["not_before"] == to_timestamp(NOW + timedelta(seconds=120))
    await sending.service.advance(replacement)
    assert send.await_count == 1


async def test_partial_delivery_cannot_create_another_generation(sending, monkeypatch):
    key = "reminders.notice.paid.before_4"
    current = await sending.service.content.snapshot(key)

    await sending.service.content.update(
        key, RichText("Example " * 1000), expected_revision=current.revision
    )
    generation, claim = await pending(sending)
    original = sending.app.session.make_request
    calls = 0

    async def interrupted(bot, method, timeout=None):
        nonlocal calls
        if method.__api_method__ == "sendMessage":
            calls += 1
            if calls == 2:
                raise TelegramNetworkError(method=method, message="Synthetic partial response loss")
        return await original(bot, method, timeout)

    monkeypatch.setattr(sending.app.session, "make_request", interrupted)
    await sending.service.advance(generation)
    job = await sending.service.repository.get(generation.send_job)
    assert job.completed_steps == 1
    assert job.phase == "ambiguous"
    async with sending.app.database.transaction() as connection:
        assert not await admission.invalidate(connection, generation, NOW)
    item = (await sending.service.observation())[1][0]
    assert await sending.service.prepare(item, claim) is None


async def test_failed_observation_records_failed_run_without_false_zero(sending):
    sending.source.observe.side_effect = RuntimeError("Synthetic native failure")
    await sending.service.tick()
    async with (
        sending.app.database.connect() as connection,
        connection.execute("SELECT phase,candidates,error_code FROM reminder_runs") as cursor,
    ):
        row = await cursor.fetchone()
    assert row["phase"] == "failed"
    assert row["candidates"] is None
    assert row["error_code"] is not None
    assert not sending.app.session.calls


async def test_unlisted_recipient_is_never_contacted_by_background_pass(sending):
    sending.allowed.return_value = False
    await sending.service.tick()
    assert not sending.app.session.calls
    async with (
        sending.app.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM reminder_generations") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0


async def test_disallowed_recipients_do_not_starve_an_allowed_recipient_later_in_queue(sending):
    others = tuple(
        replace(sending.target, telegram_id=200, client_id=index) for index in range(20, 60)
    )
    allowed = replace(sending.target, client_id=100, expiry=sending.target.expiry + 1)
    sending.source.observe.return_value = Observation(NOW, (*others, allowed), frozenset())
    sending.allowed.side_effect = lambda actor: actor == 1
    await sending.service.tick()
    assert (
        len([call for call in sending.app.session.calls if call.__api_method__ == "sendMessage"])
        == 1
    )


async def test_revoked_manual_administrator_cannot_start_its_queued_pass(sending):
    async with sending.app.database.transaction() as connection:
        await request(connection, "manual", "example-confirmation", NOW, 100)
    await sending.service.tick()
    assert not sending.app.session.calls


async def test_expired_control_context_does_not_repeat_a_confirmed_notice_or_poll_forever(sending):
    generation, _ = await pending(sending)
    # Confirm the complete text through the shared runner before simulating a
    # process interruption between its receipt and control installation.
    assert (await sending.service.runner.next(generation.send_job)).phase == "done"
    sending.clock.now += timedelta(days=8)
    await sending.service.controls(generation)
    assert await sending.service.pending() == ()
    assert (await sending.service.repository.get(generation.send_job)).phase == "done"
    assert (
        len([call for call in sending.app.session.calls if call.__api_method__ == "sendMessage"])
        == 1
    )
