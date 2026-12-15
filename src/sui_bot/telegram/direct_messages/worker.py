"""Resume confirmed sends without introducing polling or import-time side effects."""

import asyncio
import logging
from contextlib import suppress

from sui_bot.direct_messages.delivery import DirectDeliveries

LOGGER = logging.getLogger(__name__)


class DirectMessageWorker:
    def __init__(self, deliveries: DirectDeliveries) -> None:
        self.deliveries = deliveries
        self.task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self.task is not None:
            raise RuntimeError("The direct message worker is already running")
        started = asyncio.Event()
        self.task = asyncio.create_task(self._run(started), name="direct-messages")
        await started.wait()

    async def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
            self.task = None

    async def _run(self, started: asyncio.Event) -> None:
        started.set()
        while True:
            try:
                await self.deliveries.tick()
            except Exception as error:
                LOGGER.warning("Direct message work retained (%s)", type(error).__name__)
            await asyncio.sleep(2)
