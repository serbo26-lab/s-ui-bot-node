"""A reviewed proposal contains purchased facts, not permission to bypass fresh admission."""

from typing import Protocol

from pydantic import AwareDatetime, Field

from sui_bot.catalog.binding.models import GroupBinding
from sui_bot.catalog.models import Offer, Period, Positive, Value
from sui_bot.integrations.panel.models import Reference
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from sui_bot.navigation.callbacks import TOKEN
from sui_bot.orders.models import Charge, NativeOrderSnapshot, OrderKind, RequestKey
from sui_bot.orders.targets import NativeName, NativeTarget, TrialWindow


class RetainedTrial(Value):
    """A trial owned by the new bot lifecycle, never an imported old TEST card."""

    customer_ref: Reference = Field(repr=False)
    panel_key: Reference
    client_id: Positive = Field(repr=False)
    client_name: NativeName = Field(repr=False)
    window: TrialWindow = Field(repr=False)


class PurchaseAdmission(Protocol):
    async def observe_trial(self, customer_ref: str, panel_key: str) -> RetainedTrial | None: ...

    def require_available(self, panel_key: str, *, convert_trial: bool) -> None: ...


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
    group: NativeGroupFacts
    trial: RetainedTrial | None = Field(repr=False)
    charge: Charge
    expired_trial: TrialWindow | None = Field(default=None, repr=False)

    def snapshot(self) -> NativeOrderSnapshot:
        selected = self.selection
        return NativeOrderSnapshot(
            kind=OrderKind.PURCHASE,
            offer_key=selected.offer.key,
            offer_revision=selected.offer.revision,
            period_key=selected.period.key,
            period_revision=selected.period.revision,
            metadata=selected.offer.metadata,
            terms=selected.period.terms,
            charge=self.charge,
            target=NativeTarget(
                panel_key=selected.binding.panel_key,
                group_name=self.group.name,
                group_fingerprint=self.group.fingerprint(),
                expired_trial=self.expired_trial,
                client_id=self.trial.client_id if self.trial else None,
                client_name=self.trial.client_name if self.trial else None,
                client_fingerprint=self.trial.window.client_fingerprint if self.trial else None,
            ),
        )
