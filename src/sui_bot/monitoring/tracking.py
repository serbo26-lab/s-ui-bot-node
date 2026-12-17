"""Activate only entry sources that are connected to real application handlers."""

from datetime import datetime

from sui_bot.monitoring.events import Observations
from sui_bot.monitoring.models import Event
from sui_bot.storage.database import Database

ENTRY_EVENTS = (
    Event.START,
    Event.MENU,
    Event.FAQ,
    Event.SUPPORT,
    Event.TRIAL_OPEN,
    Event.PROFILE,
    Event.REFERRALS,
)


async def initialize(database: Database, *, now: datetime) -> None:
    await Observations(database).activate(ENTRY_EVENTS, now=now)
