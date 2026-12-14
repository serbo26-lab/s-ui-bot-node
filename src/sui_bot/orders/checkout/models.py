"""A reviewed proposal contains purchased facts, not permission to bypass fresh admission."""

from typing import Protocol

from pydantic import AwareDatetime, Field

from sui_bot.catalog.binding.models import GroupBinding, GroupReader
from sui_bot.catalog.models import Offer, Period, Value
from sui_bot.integrations.panel.models import AccessProfile, Page, Reference, SubscriptionSummary
from sui_bot.navigation.callbacks import TOKEN
from sui_bot.orders.models import Charge, OrderKind, OrderSnapshot, RequestKey


class PurchaseReader(GroupReader, Protocol):
    async def subscriptions(
        self, customer_ref: str, *, limit: int = 20, cursor: str | None = None
    ) -> Page[SubscriptionSummary]: ...


class PurchasePricing(Protocol):
    async def charge(self, customer_ref: str, base_minor: int) -> Charge: ...


class PurchaseUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The selected purchase is unavailable or needs a new review")


class PurchaseSelection(Value):
    customer_ref: Reference = Field(repr=False)
    offer: Offer
    period: Period
    binding: GroupBinding


class PurchaseProposal(Value):
    request_key: RequestKey = Field(repr=False)
    origin_token: str = Field(
        strict=True, min_length=24, max_length=24, pattern=TOKEN.pattern, repr=False
    )
    expires_at: AwareDatetime
    selection: PurchaseSelection = Field(repr=False)
    profile: AccessProfile
    trial: SubscriptionSummary | None = Field(repr=False)
    charge: Charge

    def snapshot(self) -> OrderSnapshot:
        selected = self.selection
        return OrderSnapshot(
            kind=OrderKind.PURCHASE,
            offer_key=selected.offer.key,
            offer_revision=selected.offer.revision,
            period_key=selected.period.key,
            period_revision=selected.period.revision,
            metadata=selected.offer.metadata,
            terms=selected.period.terms,
            charge=self.charge,
            panel_id=selected.binding.panel_id,
            profile_id=self.profile.id,
            profile_revision=self.profile.revision,
            subscription_id=self.trial.id if self.trial else None,
            subscription_revision=self.trial.revision if self.trial else None,
        )
