"""Read-only queue shares immutable delivery identity without resetting old attempts."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import SendMessage
from aiogram.types import Chat, Message

from sui_bot.reminders.models import SCOPE, Kind, Observation, Policy, Stage, Target
from sui_bot.reminders.queue import ReminderQueue
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.runner import DeliveryRunner
from tests.test_direct_message_upgrade import snapshot
from tests.trial_fixtures import NOW


@pytest.fixture
async def queue(tmp_path):
    database = Database(tmp_path / "reminders.sqlite")
    await migrate(database)
    target = Target("example", 10, 100, Kind.PAID, "Example", "Example", int(NOW.timestamp()) + 10)
    source = SimpleNamespace(
        observe=AsyncMock(return_value=Observation(NOW, (target,), frozenset({100})))
    )
    return SimpleNamespace(
        database=database,
        source=source,
        queue=ReminderQueue(source, database),
        delivery=DeliveryRepository(database),
    )


async def queued(queue, item, *, scope=SCOPE):
    return await queue.delivery.enqueue(
        scope,
        item.reference,
        item.target.telegram_id,
        [SendMessage(chat_id=item.target.telegram_id, text="Example reminder")],
        now=NOW,
    )


async def test_refresh_is_read_only_and_an_unattempted_delivery_remains_in_current_queue(queue):
    before = await snapshot(queue.database)
    first = await queue.queue.read(Policy(), now=NOW)
    assert len(first.rows) == 1
    assert first.observed_at == NOW
    assert await snapshot(queue.database) == before
    job = await queued(queue, first.rows[0])
    assert len((await queue.queue.read(Policy(), now=NOW)).rows) == 1
    assert (await queue.delivery.get(job.id)).phase == "ready"
    assert queue.source.observe.await_count == 2


@pytest.mark.parametrize("outcome", ["done", "failed", "ambiguous", "inflight"])
async def test_terminal_or_claimed_delivery_is_not_offered_as_another_send(queue, outcome):
    item = (await queue.queue.read(Policy(), now=NOW)).rows[0]
    job = await queued(queue, item)
    claim = await queue.delivery.claim(job.id, now=NOW)
    if outcome != "inflight":
        await queue.delivery.finish(
            claim,
            outcome,
            "example_outcome",
            message_id=10 if outcome == "done" else None,
            not_before=NOW,
        )
    assert (await queue.queue.read(Policy(), now=NOW)).rows == ()
    assert (await queue.delivery.get(job.id)).phase == outcome
    # Recreating the read service simulates loss of process-local state.
    assert (await ReminderQueue(queue.source, queue.database).read(Policy(), now=NOW)).rows == ()


async def test_unknown_actual_telegram_response_does_not_reopen_queue_after_restart(queue):
    item = (await queue.queue.read(Policy(), now=NOW)).rows[0]
    job = await queued(queue, item)
    bot = AsyncMock(
        spec=Bot,
        side_effect=TelegramNetworkError(
            method=SendMessage(chat_id=100, text="Example"), message="Unknown outcome"
        ),
    )
    runner = DeliveryRunner(bot, queue.delivery, AsyncMock(return_value=True), clock=lambda: NOW)
    assert (await runner.next(job.id)).phase == "ambiguous"
    assert (await ReminderQueue(queue.source, queue.database).read(Policy(), now=NOW)).rows == ()
    assert bot.await_count == 1


async def test_successful_send_remains_deduplicated_after_renewal_and_schedule_edit(queue):
    item = (await queue.queue.read(Policy(), now=NOW)).rows[0]
    job = await queued(queue, item)
    bot = AsyncMock(
        spec=Bot, return_value=Message(message_id=10, date=NOW, chat=Chat(id=100, type="private"))
    )
    runner = DeliveryRunner(bot, queue.delivery, AsyncMock(return_value=True), clock=lambda: NOW)
    assert (await runner.next(job.id)).phase == "done"
    assert (await queue.queue.read(Policy(intervals=(100, 80, 60, 20)), now=NOW)).rows == ()
    target = item.target
    queue.source.observe.return_value = Observation(
        NOW,
        (
            Target(
                target.panel_key,
                target.client_id,
                target.telegram_id,
                target.kind,
                target.name,
                target.tariff,
                target.expiry + 1,
            ),
        ),
        frozenset({100}),
    )
    renewed = (await queue.queue.read(Policy(), now=NOW)).rows
    assert len(renewed) == 1
    assert renewed[0].reference != item.reference
    assert (await queue.delivery.get(job.id)).phase == "done"
    assert bot.await_count == 1


async def test_other_sender_scope_does_not_suppress_reminder(queue):
    item = (await queue.queue.read(Policy(), now=NOW)).rows[0]
    job = await queued(queue, item, scope="another_sender")
    claim = await queue.delivery.claim(job.id, now=NOW)
    await queue.delivery.finish(claim, "done", "confirmed", message_id=10, not_before=NOW)
    assert len((await queue.queue.read(Policy(), now=NOW)).rows) == 1


async def test_more_than_one_sql_batch_has_no_missing_or_duplicate_candidates(queue):
    queue.source.observe.return_value = Observation(
        NOW,
        tuple(
            Target(
                "example",
                index,
                100,
                Kind.PAID,
                f"Example {index}",
                "Example",
                int(NOW.timestamp()) + 10,
            )
            for index in range(1, 260)
        ),
        frozenset({100}),
    )
    rows = (await queue.queue.read(Policy(), now=NOW)).rows
    for row in (rows[0], rows[127], rows[128], rows[-1]):
        job = await queued(queue, row)
        claim = await queue.delivery.claim(job.id, now=NOW)
        await queue.delivery.finish(claim, "done", "confirmed", message_id=10, not_before=NOW)
    current = (await queue.queue.read(Policy(), now=NOW)).rows
    assert len(current) == 255
    assert len({row.reference for row in current}) == 255


async def test_missed_stages_are_never_reconstructed_from_delivery_history(queue):
    observation = queue.source.observe.return_value
    queue.source.observe.return_value = Observation(
        NOW + timedelta(seconds=20), observation.targets, observation.paid_owners
    )
    rows = (await queue.queue.read(Policy(), now=NOW + timedelta(seconds=20))).rows
    assert len(rows) == 1
    assert rows[0].stage == Stage.EXPIRED
