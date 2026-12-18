"""Resume confirmed sends without introducing polling or import-time side effects."""

import logging

from sui_bot.direct_messages.delivery import DirectDeliveries
from sui_bot.jobs.periodic import PeriodicWorker

LOGGER = logging.getLogger(__name__)


class DirectMessageWorker(PeriodicWorker):
    def __init__(self, deliveries: DirectDeliveries) -> None:
        self.deliveries = deliveries
        super().__init__(deliveries.tick, name="direct-messages", interval=2, logger=LOGGER)
