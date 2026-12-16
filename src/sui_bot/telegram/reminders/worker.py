"""Own one periodic pass and stop it through the application's shared worker lifecycle."""

import logging

from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.telegram.reminders.sending import ReminderDeliveries

LOGGER = logging.getLogger(__name__)


class ReminderWorker(PeriodicWorker):
    def __init__(self, sender: ReminderDeliveries) -> None:
        super().__init__(sender.tick, name="expiry-reminders", interval=5, logger=LOGGER)
