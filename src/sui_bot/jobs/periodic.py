"""One lifecycle for periodic feature scans with retained durable work."""

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable
from contextlib import suppress


class PeriodicWorker:
    def __init__(
        self,
        cycle: Callable[[], Awaitable[None]],
        *,
        name: str,
        interval: float,
        logger: logging.Logger,
    ) -> None:
        if not name or not math.isfinite(interval) or interval <= 0:
            raise ValueError("A periodic task needs a name and a positive finite interval")
        self.cycle, self.name, self.interval, self.logger = cycle, name, interval, logger
        self.task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self.task is not None:
            raise RuntimeError("The worker is already running")
        started = asyncio.Event()
        self.task = asyncio.create_task(self._run(started), name=self.name)
        await started.wait()

    async def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()
            try:
                with suppress(asyncio.CancelledError):
                    await self.task
            finally:
                self.task = None

    async def _run(self, started: asyncio.Event) -> None:
        started.set()
        while True:
            try:
                await self.cycle()
            except Exception as error:
                self.logger.warning(
                    "%s retained pending work (%s)",
                    self.name,
                    type(error).__name__,
                    extra={"service_code": "worker_cycle"},
                )
            # A cycle can replace cancellation with a cleanup error or return normally.
            task = asyncio.current_task()
            if task is not None and task.cancelling():
                return
            await asyncio.sleep(self.interval)
