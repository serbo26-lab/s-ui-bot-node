"""A bound invoice and one immutable verified receipt do not imply applied access."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import UUID

from sui_bot.integrations.platega.models import (
    ExpectedPayment,
    MatchedCharge,
    Transaction,
    VerifiedPayment,
)


def reference_payload(order_id: str) -> str:
    return "order:" + order_id


class PaymentUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The order payment is unavailable")


class PaymentReferenceConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The order or transaction already has another payment reference")


class PaymentReader(Protocol):
    async def transaction(self, transaction_id: UUID) -> Transaction: ...


@dataclass(frozen=True)
class PaymentReference:
    order_id: str = field(repr=False)
    customer_ref: str = field(repr=False)
    expected: ExpectedPayment = field(repr=False)
    created_at: datetime


@dataclass(frozen=True)
class PaymentReceipt:
    reference: PaymentReference = field(repr=False)
    evidence: VerifiedPayment = field(repr=False)
    verified_at: datetime


def matches_reference(reference: PaymentReference, evidence: MatchedCharge) -> bool:
    expected = reference.expected
    return (
        evidence.transaction_id,
        evidence.merchant_id,
        evidence.payload,
        evidence.order_amount_minor,
    ) == (expected.transaction_id, expected.merchant_id, expected.payload, expected.amount_minor)
