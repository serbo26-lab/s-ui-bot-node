"""Bounded provider observations are distinct from an accepted order payment."""

from decimal import Decimal, InvalidOperation
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from sui_bot.identifiers import SQLITE_INTEGER_MAX

Minor = Annotated[int, Field(strict=True, gt=0, le=SQLITE_INTEGER_MAX)]
Payload = Annotated[str, StringConstraints(strict=True, pattern=r"^[!-~]{1,256}$")]
Money = Annotated[Decimal, Field(ge=0, le=Decimal("92233720368547758.07"))]


def identifier(value: Any) -> UUID:
    if isinstance(value, UUID):
        return value
    if not isinstance(value, str) or len(value) != 36:
        raise ValueError("A canonical transaction or merchant UUID is required")
    parsed = UUID(value)
    if str(parsed) != value.lower():
        raise ValueError("A canonical transaction or merchant UUID is required")
    return parsed


def decimal_value(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError("An exact decimal amount is required")
    if len(str(value)) > 64:
        raise ValueError("Decimal amount is too long")
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise ValueError("An exact decimal amount is required") from None
    if not result.is_finite():
        raise ValueError("A finite decimal amount is required")
    return result


class Value(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", hide_input_in_errors=True, revalidate_instances="always"
    )


class ExpectedPayment(Value):
    transaction_id: UUID = Field(repr=False)
    merchant_id: UUID = Field(repr=False)
    payload: Payload = Field(repr=False)
    amount_minor: Minor

    _identifiers = field_validator("transaction_id", "merchant_id", mode="before")(identifier)


class Transaction(Value):
    id: UUID = Field(repr=False)
    merchant_id: UUID = Field(repr=False)
    payload: Payload = Field(repr=False)
    status: str = Field(strict=True, min_length=1, max_length=64)
    currency: str = Field(strict=True, min_length=1, max_length=8)
    amount: Money
    commission: Money | None = None
    commission_type: int | None = Field(default=None, strict=True, ge=0, le=1)
    payment_method: str | None = Field(default=None, strict=True, max_length=64)
    paid_amount: Money | None = None
    pending_amount: Money | None = None
    refunded_amount: Money | None = None

    _identifiers = field_validator("id", "merchant_id", mode="before")(identifier)

    @field_validator(
        "amount", "commission", "paid_amount", "pending_amount", "refunded_amount", mode="before"
    )
    @classmethod
    def exact_amounts(cls, value: Any) -> Decimal | None:
        return None if value is None else decimal_value(value)


class MatchedCharge(Value):
    transaction_id: UUID = Field(repr=False)
    merchant_id: UUID = Field(repr=False)
    payload: Payload = Field(repr=False)
    order_amount_minor: Minor
    received_amount_minor: Minor
    customer_fee_minor: int = Field(strict=True, ge=0, le=SQLITE_INTEGER_MAX)
    rounding_minor: int = Field(strict=True, ge=0, lt=100)


class VerifiedPayment(MatchedCharge):
    """Strictly verified CONFIRMED money, independent of entitlement application."""


class CorrelatedTransaction(MatchedCharge):
    """Matching invoice identity and charge are not proof that money was paid."""

    provider_status: str = Field(strict=True, min_length=1, max_length=64)
