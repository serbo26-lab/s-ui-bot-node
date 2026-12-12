"""The actual worker closes only due answered tickets and isolates maintenance failures."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sui_bot.content.models import RichText
from sui_bot.support.models import Actor, Payload
from sui_bot.telegram.support.closure import SupportClosure
from sui_bot.telegram.support.publication.worker import PublicationWorker
from tests.support.telegram_app import NOW, create_harness


@pytest.fixture
async def runtime(tmp_path):
    app = await create_harness(tmp_path)
    worker = app.dispatcher.startup.handlers[0].callback.__self__
    support = worker.maintenance.__self__.support
    clock = SimpleNamespace(now=NOW)
    worker.maintenance.__self__.clock = lambda: clock.now
    return SimpleNamespace(app=app, support=support, worker=worker, clock=clock)


async def waiting(runtime, owner=100, *, answer=True):
    receipt = await runtime.support.create(
        Actor(owner),
        "Synthetic waiting question",
        Payload(RichText("Public question")),
        source_key="waiting",
        now=NOW,
    )
    if answer:
        await runtime.support.reply(
            Actor(1, True),
            receipt.ticket_id,
            Payload(RichText("Public answer")),
            source_key=f"answer:{owner}",
            now=NOW,
        )
    return receipt.ticket_id


async def closures(runtime):
    async with (
        runtime.app.database.connect() as connection,
        connection.execute(
            "SELECT ticket_id,audience,kind FROM support_delivery_intents WHERE kind='auto_close' "
            "ORDER BY id"
        ) as cursor,
    ):
        return [tuple(row) for row in await cursor.fetchall()]


async def test_real_composition_closes_at_the_48_hour_boundary_with_one_owner_intent(runtime):
    identifier = await waiting(runtime)
    runtime.clock.now = NOW + timedelta(hours=48, microseconds=-1)
    await runtime.worker.cycle()
    assert (await runtime.support.get(Actor(100), identifier)).status == "answered"
    runtime.clock.now = NOW + timedelta(hours=48, seconds=30)
    await runtime.worker.cycle()
    ticket = await runtime.support.get(Actor(100), identifier)
    assert ticket.status == "closed"
    assert ticket.closed_at == runtime.clock.now
    assert await closures(runtime) == [(identifier, "owner", "auto_close")]
    history = await runtime.support.history(Actor(100), identifier)
    assert history[-1].body.text == "support.event.auto_closed"
    assert history[-1].created_at == runtime.clock.now
    alerts = [
        call.text for call in runtime.app.session.calls if call.__api_method__ == "sendMessage"
    ]
    assert all("закрыто автоматически" not in text for text in alerts)


async def test_waiting_administrator_ticket_is_not_closed_by_old_age(runtime):
    identifier = await waiting(runtime, answer=False)
    runtime.clock.now = NOW + timedelta(days=100)
    await runtime.worker.cycle()
    assert (await runtime.support.get(Actor(100), identifier)).status == "open"
    assert await closures(runtime) == []


@pytest.mark.parametrize("reply", [False, True])
async def test_public_user_reply_cancels_the_deadline_while_private_note_does_not(runtime, reply):
    identifier = await waiting(runtime)
    await runtime.support.reply(
        Actor(100) if reply else Actor(1, True),
        identifier,
        Payload(RichText("Later user reply" if reply else "Internal note")),
        source_key="later",
        note=not reply,
        now=NOW + timedelta(hours=47),
    )
    runtime.clock.now = NOW + timedelta(hours=48)
    await runtime.worker.cycle()
    assert (await runtime.support.get(Actor(100), identifier)).status == (
        "open" if reply else "closed"
    )
    assert len(await closures(runtime)) == (0 if reply else 1)


async def test_a_later_public_administrator_answer_resets_the_deadline(runtime):
    identifier = await waiting(runtime)
    await runtime.support.reply(
        Actor(1, True),
        identifier,
        Payload(RichText("Follow-up answer")),
        source_key="follow-up",
        now=NOW + timedelta(hours=47),
    )
    runtime.clock.now = NOW + timedelta(hours=48)
    await runtime.worker.cycle()
    assert (await runtime.support.get(Actor(100), identifier)).status == "answered"
    runtime.clock.now = NOW + timedelta(hours=95)
    await runtime.worker.cycle()
    assert (await runtime.support.get(Actor(100), identifier)).status == "closed"


async def test_bounded_batches_continue_on_later_ticks_and_restart_does_not_duplicate_events(
    runtime,
):
    identifiers = [await waiting(runtime, owner) for owner in (100, 200, 300)]
    runtime.clock.now = NOW + timedelta(hours=48)
    closure = runtime.worker.maintenance.__self__
    closure.limit = 2
    await runtime.worker.cycle()
    assert len(await closures(runtime)) == 2
    runtime.clock.now += timedelta(seconds=29)
    await runtime.worker.cycle()
    assert len(await closures(runtime)) == 2
    runtime.clock.now += timedelta(seconds=1)
    await runtime.worker.cycle()
    assert [row[0] for row in await closures(runtime)] == identifiers
    restart = SupportClosure(runtime.support, clock=lambda: runtime.clock.now)
    await restart.tick()
    assert [row[0] for row in await closures(runtime)] == identifiers


async def test_overlapping_closure_workers_commit_each_system_message_and_intent_once(runtime):
    identifier = await waiting(runtime)
    now = NOW + timedelta(hours=48)
    first, second = [SupportClosure(runtime.support, clock=lambda: now) for _ in range(2)]
    await asyncio.gather(first.tick(), second.tick())
    assert await closures(runtime) == [(identifier, "owner", "auto_close")]
    assert len(await runtime.support.history(Actor(100), identifier)) == 3


async def test_a_closure_failure_does_not_stop_sender_or_history_recovery_and_retry_is_bounded(
    runtime, monkeypatch, caplog
):
    identifier = await waiting(runtime)
    runtime.clock.now = NOW + timedelta(hours=48)
    original = runtime.support.auto_close
    fault = AsyncMock(side_effect=RuntimeError("Synthetic private storage failure"))
    monkeypatch.setattr(runtime.support, "auto_close", fault)
    before, publish = AsyncMock(return_value=True), AsyncMock(return_value=True)
    worker = PublicationWorker(
        SimpleNamespace(tick=publish), before_tick=before, maintenance=runtime.worker.maintenance
    )
    await worker.cycle()
    await worker.cycle()
    assert fault.await_count == 1
    assert before.await_count == publish.await_count == 2
    assert "Synthetic private storage failure" not in caplog.text
    assert len(caplog.records) == 1
    monkeypatch.setattr(runtime.support, "auto_close", original)
    runtime.clock.now += timedelta(seconds=30)
    await worker.cycle()
    assert (await runtime.support.get(Actor(100), identifier)).status == "closed"


async def test_sender_failure_still_allows_publication_recovery(runtime):
    publisher = AsyncMock(return_value=True)
    worker = PublicationWorker(
        SimpleNamespace(tick=publisher), before_tick=AsyncMock(side_effect=RuntimeError())
    )
    await worker.cycle()
    publisher.assert_awaited_once()


@pytest.mark.parametrize("limit", [True, 0, 129])
def test_invalid_closure_batch_sizes_are_rejected(limit):
    with pytest.raises(ValueError):
        SupportClosure(SimpleNamespace(), limit=limit)
