"""Lifecycle-owned polling; application construction starts no background work."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress

from sui_bot.telegram.support.publication.publisher import HistoryPublisher

LOGGER = logging.getLogger(__name__)


class PublicationWorker:
    def __init__(
        self,
        publisher: HistoryPublisher,
        *,
        before_tick: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        self.publisher = publisher
        self.before_tick = before_tick
        self.task: asyncio.Task[None] | None = None
        self._failed = False

    async def start(self) -> None:
        if self.task is not None:
            raise RuntimeError("The support publication worker is already running")
        self._failed = False
        started = asyncio.Event()
        self.task = asyncio.create_task(self._run(started), name="support-publication")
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
            await self.cycle()
            await asyncio.sleep(1)

    async def cycle(self) -> None:
        code = "item_failure"
        try:
            ready = await self.before_tick() if self.before_tick is not None else True
            failed = await self.publisher.tick() is False or not ready
        except Exception as error:
            failed, code = True, type(error).__name__
        if failed and not self._failed:
            LOGGER.error(
                "Support presentation recovery failed; pending work was retained (%s)", code
            )
        self._failed = failed
