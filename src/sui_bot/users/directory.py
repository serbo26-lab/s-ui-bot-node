"""Read known users and complete access eligibility without a second identity registry."""

from datetime import datetime
from enum import StrEnum

from sui_bot.subscriptions.catalog import PlanReader
from sui_bot.subscriptions.reading import NativeSubscriptions
from sui_bot.users.access import AccessUnavailable as AccessUnavailable
from sui_bot.users.access import ActiveAccessSource, NewTrialUsers
from sui_bot.users.models import DirectoryPage, DirectoryPosition
from sui_bot.users.repository import CustomerRepository


class Mode(StrEnum):
    ACTIVE = "active"
    ALL = "all"


class UserDirectory:
    def __init__(
        self,
        users: CustomerRepository,
        panel: NativeSubscriptions | None,
        plans: PlanReader,
        trials: NewTrialUsers | None,
    ) -> None:
        self.users, self.panel, self.plans, self.trials = users, panel, plans, trials

    async def read(
        self,
        *,
        now: datetime,
        mode: Mode = Mode.ACTIVE,
        query: str | None = None,
        after: DirectoryPosition | None = None,
    ) -> DirectoryPage:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("An access observation needs an aware timestamp")
        if mode not in Mode:
            raise ValueError("Unknown directory mode")
        selected = await self._active(now) if mode == Mode.ACTIVE else None
        return await self.users.directory(query=query, after=after, telegram_ids=selected, limit=10)

    async def _active(self, now: datetime) -> set[int]:
        source = ActiveAccessSource(self.panel, self.plans, self.trials)
        return set((await source.observe(now=now)).combined)
