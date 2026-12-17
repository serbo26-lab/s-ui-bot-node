"""Share current commercial and genuine new-trial populations without another registry."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sui_bot.catalog.markers.models import Plan
from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.subscriptions.catalog import CatalogChanged, PlanReader
from sui_bot.subscriptions.reading import NativeSubscriptions, PaidSubscriptions
from sui_bot.users.repository import TGID


def enabled_access(client: NativeClientSummary, now: datetime) -> bool:
    return client.enable and (client.expiry <= 0 or client.expiry > int(now.timestamp()))


class AccessUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Complete current paid/trial eligibility is unavailable")


class NewTrialUsers(Protocol):
    async def active_ids(self, *, now: datetime) -> Collection[int]: ...


@dataclass(frozen=True)
class ActiveAccess:
    paid: frozenset[int] = frozenset()
    trial: frozenset[int] = frozenset()

    @property
    def combined(self) -> frozenset[int]:
        return self.paid | self.trial


class ActiveAccessSource:
    def __init__(
        self,
        panel: NativeSubscriptions | None,
        plans: PlanReader,
        trials: NewTrialUsers | None,
    ) -> None:
        self.panel, self.plans, self.trials = panel, plans, trials

    async def observe(
        self, *, now: datetime, paid: bool = True, trial: bool = True
    ) -> ActiveAccess:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("An access observation needs an aware timestamp")
        plans = await self.plans.read() if paid else ()
        paid_ids = await self._paid(plans, now) if paid else frozenset()
        trial_ids: frozenset[int] = frozenset()
        if trial:
            if self.trials is None:
                raise AccessUnavailable()
            trial_ids = frozenset(
                TGID.validate_python(identifier)
                for identifier in await self.trials.active_ids(now=now)
            )
        if paid and await self.plans.read() != plans:
            raise CatalogChanged()
        return ActiveAccess(paid_ids, trial_ids)

    async def _paid(self, plans: tuple[Plan, ...], now: datetime) -> frozenset[int]:
        if self.panel is None:
            raise AccessUnavailable()
        reader = PaidSubscriptions(self.panel, {row.marker: row.offer_key for row in plans})
        selected = frozenset(
            access.markers.telegram_id
            for access in await reader.list_all()
            if enabled_access(access.client, now)
        )
        return selected
