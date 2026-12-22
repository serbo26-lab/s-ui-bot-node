"""Shared task construction validates intervals without starting application work."""

import asyncio
import logging
from unittest.mock import AsyncMock

import pytest

from sui_bot.jobs.periodic import PeriodicWorker


@pytest.mark.parametrize("name,interval", [("", 1), ("example", 0), ("example", float("nan"))])
def test_invalid_periodic_parameters_fail_before_start(name, interval):
    callback = AsyncMock()
    logger = logging.getLogger(__name__)
    with pytest.raises(ValueError):
        PeriodicWorker(callback, name=name, interval=interval, logger=logger)
    callback.assert_not_called()


@pytest.mark.parametrize("fail_cleanup", [False, True])
async def test_stop_does_not_retry_a_cycle_that_consumes_cancellation(fail_cleanup):
    entered = asyncio.Event()

    async def cycle():
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            if fail_cleanup:
                raise RuntimeError("cleanup failed") from None

    worker = PeriodicWorker(cycle, name="example", interval=60, logger=logging.getLogger(__name__))
    await worker.start()
    await entered.wait()
    stop = asyncio.create_task(worker.stop())
    try:
        done, _ = await asyncio.wait([stop], timeout=3)
        assert stop in done
        assert worker.task is None
    finally:
        if not stop.done():
            stop.cancel()
        await stop
