"""Bounded runtime closure; ticket deadlines and owner intents stay in the domain."""

from collections.abc import Callable
from datetime import datetime, timedelta

from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.delivery.runner import utc_now


class SupportClosure:
    def __init__(
        self,
        support: SupportRepository,
        *,
        clock: Callable[[], datetime] = utc_now,
        limit: int = 128,
    ) -> None:
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("Invalid support closure batch size")
        self.support, self.clock, self.limit = support, clock, limit
        self.next_run: datetime | None = None

    async def tick(self) -> bool:
        now = self.clock()
        if self.next_run is not None and now < self.next_run:
            return True
        self.next_run = now + timedelta(seconds=30)
        await self.support.auto_close(now=now, limit=self.limit)
        return True
