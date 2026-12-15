"""Read current paid access against SQL catalog markers without a per-client registry."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from sui_bot.catalog.markers.models import Plan
from sui_bot.identifiers import positive
from sui_bot.integrations.panel.native.models import NativeClient, NativeClientSummary
from sui_bot.subscriptions.reading import NativeSubscriptions, PaidAccess, PaidSubscriptions


class PlanReader(Protocol):
    async def read(self) -> tuple[Plan, ...]: ...


class CatalogChanged(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The commercial marker catalog changed during the native read")


@dataclass(frozen=True)
class TrialDetails:
    client: NativeClient = field(repr=False)
    offer_title: str


class TrialReader(Protocol):
    async def list(self, telegram_id: int) -> tuple[NativeClientSummary, ...]: ...

    async def get(self, telegram_id: int, client_id: int) -> TrialDetails: ...


def offer_title(plans: tuple[Plan, ...], access: PaidAccess[NativeClient] | TrialDetails) -> str:
    if isinstance(access, TrialDetails):
        return access.offer_title
    return next(value.title for value in plans if value.offer_key == access.markers.offer_key)


@dataclass(frozen=True)
class SubscriptionCard:
    access: PaidAccess[NativeClient] | TrialDetails = field(repr=False)
    offer_title: str
    position: int
    total: int
    previous_id: int | None = field(repr=False)
    next_id: int | None = field(repr=False)
    observed_at: datetime
    is_trial: bool = False


class CustomerSubscriptions:
    def __init__(
        self,
        panel: NativeSubscriptions,
        plans: PlanReader,
        trials: TrialReader | None = None,
    ) -> None:
        self.panel, self.plans, self.trials = panel, plans, trials

    async def selected(
        self,
        actor_id: int,
        identifier: int | None,
        trial_ids: set[int],
        paid: PaidSubscriptions,
    ) -> PaidAccess[NativeClient] | TrialDetails | None:
        if identifier is None:
            return None
        if identifier in trial_ids and self.trials is not None:
            return await self.trials.get(actor_id, identifier)
        return await paid.get(actor_id, identifier)

    async def read(self, actor_id: int, client_id: int | None = None) -> SubscriptionCard | None:
        positive(actor_id)
        if client_id is not None:
            positive(client_id)
        plans = await self.plans.read()
        service = PaidSubscriptions(self.panel, {value.marker: value.offer_key for value in plans})
        paid = await service.list(actor_id)
        trials = await self.trials.list(actor_id) if self.trials is not None else ()
        paid_ids = {value.client.id for value in paid}
        trial_ids = {value.id for value in trials}
        if paid_ids & trial_ids or len(trial_ids) != len(trials):
            raise CatalogChanged()
        identifiers = sorted(paid_ids | trial_ids)
        # Recheck the exact card after listing; an old view/list is not current
        # owner proof. A stale requested ID never selects another subscription.
        identifier = client_id
        if identifier is None and identifiers:
            identifier = identifiers[0]
        is_trial = identifier in trial_ids
        selected = await self.selected(actor_id, identifier, trial_ids, service)
        if await self.plans.read() != plans:
            raise CatalogChanged()
        if selected is None:
            return None
        # A concurrent list/detail disagreement is unavailable, not an empty list
        # or a guessed successor. Refresh can request a new current observation.
        if selected.client.id not in identifiers:
            raise CatalogChanged()
        index = identifiers.index(selected.client.id)
        return SubscriptionCard(
            selected,
            offer_title(plans, selected),
            index + 1,
            len(identifiers),
            identifiers[index - 1] if index else None,
            identifiers[index + 1] if index + 1 < len(identifiers) else None,
            datetime.now(UTC),
            is_trial,
        )
