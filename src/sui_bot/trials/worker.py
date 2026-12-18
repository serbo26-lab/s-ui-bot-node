"""Observe new trial completion in bounded pages without changing native access."""

import logging
from collections.abc import Callable
from datetime import datetime

from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.trials.history import TrialHistory
from sui_bot.trials.issuance import utc_now

LOGGER = logging.getLogger(__name__)


class TrialHistoryWorker(PeriodicWorker):
    def __init__(
        self,
        history: TrialHistory,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.history, self.clock, self.position = history, clock, 0
        super().__init__(self.observe, name="trial-history", interval=60, logger=LOGGER)

    async def observe(self) -> None:
        self.position = await self.history.observe(now=self.clock(), after=self.position)
