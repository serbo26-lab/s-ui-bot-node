"""Validated purchased values never derive price, quota or period from a later catalog read."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from sui_bot.catalog.models import CatalogKey, OfferMetadata, PeriodTerms, Positive, Value
from sui_bot.identifiers import SQLITE_INTEGER_MAX
from sui_bot.integrations.panel.models import Reference
from sui_bot.orders.targets import NativeTarget

RequestKey = Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{32}$")]
Minor = Annotated[int, Field(strict=True, ge=0, le=SQLITE_INTEGER_MAX)]


class OrderKind(StrEnum):
    PURCHASE = "purchase"
    RENEW = "renew"
    CHANGE = "change"


class Charge(Value):
    base_minor: Minor
    discount_minor: Minor = 0

    @model_validator(mode="after")
    def bounded_discount(self) -> Charge:
        if self.discount_minor > self.base_minor:
            raise ValueError("An order discount cannot exceed its original charge")
        return self

    @property
    def amount_minor(self) -> int:
        return self.base_minor - self.discount_minor


class PurchasedConditions(Value):
    kind: OrderKind
    offer_key: CatalogKey
    offer_revision: Positive
    period_key: CatalogKey
    period_revision: Positive
    metadata: OfferMetadata
    terms: PeriodTerms
    charge: Charge

    @model_validator(mode="after")
    def period_price(self) -> PurchasedConditions:
        if self.kind != OrderKind.CHANGE and self.charge.base_minor != self.terms.price_minor:
            raise ValueError("Purchase and renewal charge the selected period before discount")
        return self


class OrderSnapshot(PurchasedConditions):
    """Historical v1 fields and canonical stored meaning remain unchanged."""

    schema_version: Literal[1] = 1
    panel_id: Reference
    profile_id: Reference
    profile_revision: Positive
    subscription_id: Reference | None = Field(default=None, repr=False)
    subscription_revision: Positive | None = None

    @model_validator(mode="after")
    def purchase_context(self) -> OrderSnapshot:
        if (self.subscription_id is None) != (self.subscription_revision is None):
            raise ValueError("An existing subscription requires its reviewed revision")
        if self.kind != OrderKind.PURCHASE and self.subscription_id is None:
            raise ValueError("Renewal and tariff change target an existing subscription")
        return self


class NativeOrderSnapshot(PurchasedConditions):
    schema_version: Literal[2] = 2
    target: NativeTarget

    @model_validator(mode="before")
    @classmethod
    def exact_native_version(cls, value: object) -> object:
        if isinstance(value, dict) and type(value.get("schema_version", 2)) is not int:
            raise ValueError("The native snapshot version is an exact integer")
        return value

    @model_validator(mode="after")
    def native_context(self) -> NativeOrderSnapshot:
        if self.kind != OrderKind.PURCHASE and self.target.client_id is None:
            raise ValueError("Renewal and tariff change target an observed native client")
        return self


type PurchasedSnapshot = Annotated[
    OrderSnapshot | NativeOrderSnapshot, Field(discriminator="schema_version")
]


class OrderUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The commercial order is unavailable")


class OrderConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The order request identity was reused with different purchased terms")


class OrderDisabled(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Starting this commercial action is disabled")


class ActiveOrderConflict(RuntimeError):
    def __init__(self, order_id: str) -> None:
        super().__init__("The customer already has an unfinished commercial order")
        self.order_id = order_id


@dataclass(frozen=True)
class Order:
    id: str = field(repr=False)
    customer_ref: str = field(repr=False)
    request_key: str = field(repr=False)
    snapshot: PurchasedSnapshot = field(repr=False)
    created_at: datetime
