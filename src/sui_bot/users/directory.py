"""Read known users and complete access eligibility without a second identity registry."""

from collections.abc import Collection
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from sui_bot.subscriptions.catalog import CatalogChanged, PlanReader
from sui_bot.subscriptions.reading import NativeSubscriptions, PaidSubscriptions
from sui_bot.users.models import DirectoryPage, DirectoryPosition
from sui_bot.users.repository import TGID, CustomerRepository


class Mode(StrEnum):
    ACTIVE = "active"
    ALL = "all"


class AccessUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Complete current paid/trial eligibility is unavailable")


class NewTrialUsers(Protocol):
    async def active_ids(self, *, now: datetime) -> Collection[int]: ...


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
        if self.panel is None or self.trials is None:
            raise AccessUnavailable()
        plans = await self.plans.read()
        paid = PaidSubscriptions(self.panel, {row.marker: row.offer_key for row in plans})
        selected = {
            access.markers.telegram_id
            for access in await paid.list_all()
            if access.client.enable
            and (access.client.expiry <= 0 or access.client.expiry > int(now.timestamp()))
        }
        selected.update(
            TGID.validate_python(identifier) for identifier in await self.trials.active_ids(now=now)
        )
        if await self.plans.read() != plans:
            raise CatalogChanged()
        return selected
