"""Bounded periodic refresh shares application lifecycle and never starts on import."""

import asyncio
import logging
from contextlib import suppress

from sui_bot.telegram.menu.receipts.models import Reason
from sui_bot.telegram.menu.refresh import MenuRefresh

LOGGER = logging.getLogger(__name__)


class MenuRefreshWorker:
    def __init__(self, refresh: MenuRefresh) -> None:
        self.refresh = refresh
        self.task: asyncio.Task[None] | None = None
        self.position = 0

    async def start(self) -> None:
        if self.task is not None:
            raise RuntimeError("The menu refresh worker is already running")
        started = asyncio.Event()
        self.task = asyncio.create_task(self._run(started), name="menu-refresh")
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
                await self.cycle()
            except Exception as error:
                LOGGER.warning("Menu scan retained pending work (%s)", type(error).__name__)
            await asyncio.sleep(5)

    async def cycle(self) -> None:
        for job_id in await self.refresh.receipts.due(now=self.refresh.clock()):
            try:
                await self.refresh.retry(job_id)
            except Exception as error:
                LOGGER.warning("Menu retry retained pending work (%s)", type(error).__name__)
        recipients = await self.refresh.receipts.recipients(after=self.position, limit=16)
        for actor_id in recipients:
            await self.refresh.automatic(actor_id, reason=Reason.PERIODIC)
            self.position = actor_id
        if len(recipients) < 16:
            self.position = 0
