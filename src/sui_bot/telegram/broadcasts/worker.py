"""The existing application lifecycle owns bounded confirmed broadcast progress."""

import logging

from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.telegram.broadcasts.delivery import BroadcastDeliveries

LOGGER = logging.getLogger(__name__)


class BroadcastWorker(PeriodicWorker):
    def __init__(self, delivery: BroadcastDeliveries) -> None:
        super().__init__(delivery.tick, name="broadcasts", interval=1, logger=LOGGER)
