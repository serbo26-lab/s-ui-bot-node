"""Bounded periodic refresh shares application lifecycle and never starts on import."""

import asyncio
import logging
from contextlib import suppress

from sui_bot.telegram.menu.keyboard import MenuLayout, MenuPage
from sui_bot.telegram.menu.receipts.models import Reason, fingerprint
from sui_bot.telegram.menu.refresh import MenuRefresh
from sui_bot.trials.issuance import TrialMenuPage

PAGE_SIZE = 16
LOGGER = logging.getLogger(__name__)


class MenuRefreshWorker:
    def __init__(self, refresh: MenuRefresh) -> None:
        self.refresh = refresh
        self.task: asyncio.Task[None] | None = None
        self.position = 0
        self.layout: MenuLayout | None = None
        self.startup = True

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
        async with self.refresh.content.database.action():
            await self._retry_due()
            layout = await self.refresh.keyboard.layout()
            if self.layout != layout:
                self.position = 0
                self.startup = self.layout is None
            elif not self.position:
                return
            await self._page(layout)
            self.layout = layout

    async def _retry_due(self) -> None:
        for job_id in await self.refresh.receipts.due(now=self.refresh.clock()):
            try:
                await self.refresh.retry(job_id)
            except Exception as error:
                LOGGER.warning("Menu retry retained pending work (%s)", type(error).__name__)

    async def _page(self, layout: MenuLayout) -> None:
        recipients = await self.refresh.receipts.recipients(after=self.position, limit=PAGE_SIZE)
        page = MenuPage(layout, TrialMenuPage())
        keyboard = self.refresh.keyboard
        # Both trial states are legitimate on restart. A local change while
        # running must still re-evaluate users when the trial button returns.
        known = (
            {
                (admin, fingerprint(layout.render(administrator=admin, trial=trial)))
                for admin in (True, False)
                for trial in (True, False)
            }
            if self.startup
            else set()
        )
        for actor_id, previous in recipients:
            if (keyboard.administrator(actor_id), previous) not in known:
                await self.refresh.automatic(actor_id, reason=Reason.PERIODIC, page=page)
            self.position = actor_id
        if len(recipients) < PAGE_SIZE:
            self.position = 0
