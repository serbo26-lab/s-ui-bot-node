"""Bounded worker hints never replace durable polling or leak background tasks."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, call
from uuid import UUID

import pytest

from sui_bot.payments.reconciliation.models import LeaseLost
from sui_bot.payments.runtime.settings import ReconciliationWorkerSettings
from sui_bot.payments.runtime.worker import ReconciliationWorker
from tests.test_payment_evidence import OTHER
from tests.test_platega_client import SECRET, TRANSACTION


def worker(**limits):
    service = SimpleNamespace(
        run=AsyncMock(return_value=None), work=SimpleNamespace(get=AsyncMock(return_value=None))
    )
    return ReconciliationWorker(service, ReconciliationWorkerSettings(**limits))


async def test_construction_starts_no_task_and_a_cycle_is_bounded():
    value = worker(batch_size=3)
    assert value.task is None
    value.reconciler.run.assert_not_awaited()
    value.reconciler.run.return_value = object()
    await value.cycle()
    assert value.reconciler.run.await_count == 3


async def test_duplicate_and_overflow_hints_keep_polling_capacity():
    value = worker(batch_size=2, wake_limit=1)
    value.wake(UUID(TRANSACTION))
    value.wake(UUID(TRANSACTION))
    value.wake(UUID(OTHER))
    assert tuple(value.targets) == (UUID(TRANSACTION),)
    await value.cycle()
    assert value.reconciler.run.await_args_list == [call(UUID(TRANSACTION)), call(None)]
    assert value.targets == {}


async def test_hint_waiting_for_due_time_is_retained_and_general_poll_still_runs():
    value = worker(batch_size=2)
    value.reconciler.work.get.return_value = SimpleNamespace(
        requested_generation=2, completed_generation=1
    )
    value.wake(UUID(TRANSACTION))
    await value.cycle()
    assert tuple(value.targets) == (UUID(TRANSACTION),)
    assert value.reconciler.run.await_args_list == [call(UUID(TRANSACTION)), call(None)]


async def test_one_failed_hint_does_not_starve_another_hint_or_general_poll(caplog):
    value = worker(batch_size=3)

    async def process(target):
        if target == UUID(TRANSACTION):
            raise RuntimeError(SECRET)
        return object() if target is not None else None

    value.reconciler.run.side_effect = process
    value.wake(UUID(TRANSACTION))
    value.wake(UUID(OTHER))
    await value.cycle()
    assert value.reconciler.run.await_count == 3
    assert SECRET not in caplog.text


async def test_superseded_claim_is_not_reported_as_a_transport_failure(caplog):
    value = worker()
    value.reconciler.run.side_effect = LeaseLost()
    await value.cycle()
    assert caplog.text == ""


async def test_start_stop_awaits_current_work_and_supports_idempotent_stop():
    value = worker()
    entered = asyncio.Event()

    async def waiting(target):
        entered.set()
        await asyncio.Future()

    value.reconciler.run.side_effect = waiting
    await value.start()
    await asyncio.wait_for(entered.wait(), timeout=1)
    with pytest.raises(RuntimeError, match="already running"):
        await value.start()
    task = value.task
    await value.stop()
    assert task.done()
    assert value.task is None
    await value.stop()


async def test_idle_worker_uses_periodic_fallback_and_wakeups():
    value = worker(interval_seconds=1)
    visited = asyncio.Event()

    async def idle(target):
        visited.set()
        return None

    value.reconciler.run.side_effect = idle
    try:
        await value.start()
        await asyncio.wait_for(visited.wait(), timeout=1)
        visited.clear()
        value.wake(UUID(TRANSACTION))
        await asyncio.wait_for(visited.wait(), timeout=2)
    finally:
        await value.stop()
    assert value.task is None
