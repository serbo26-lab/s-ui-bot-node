"""A fenced provider read records evidence, never applied access."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sui_bot.integrations.platega.models import CorrelatedTransaction
from sui_bot.payments.models import PaymentReceipt


class LeaseLost(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Provider reconciliation work has another current owner")


class Code(StrEnum):
    MATCHED = "matched"
    UNMATCHED = "unmatched"
    REFERENCE_CONFLICT = "reference_conflict"
    LOCAL_INTEGRITY = "local_integrity_error"
    PROVIDER_TRANSPORT = "provider_transport_error"
    PROVIDER_RESPONSE = "provider_response_error"
    PROVIDER_PROTOCOL = "provider_protocol_error"
    PROVIDER_SIZE = "provider_response_too_large"
    PROVIDER_ERROR = "provider_error"
    DATA_INVALID = "data_invalid"
    TRANSACTION = "verification_transaction"
    MERCHANT = "verification_merchant"
    PAYLOAD = "verification_payload"
    CURRENCY = "verification_currency"
    AMOUNT = "verification_amount"


@dataclass(frozen=True)
class Work:
    merchant_id: UUID = field(repr=False)
    transaction_id: UUID = field(repr=False)
    requested_generation: int
    completed_generation: int
    latest_event_id: int | None
    next_attempt_at: datetime
    lease_token: str | None = field(repr=False)
    lease_generation: int | None
    lease_until: datetime | None
    attempt_count: int
    failure_streak: int
    last_code: Code | None
    last_finished_at: datetime | None


@dataclass(frozen=True)
class Claim:
    merchant_id: UUID = field(repr=False)
    transaction_id: UUID = field(repr=False)
    token: str = field(repr=False)
    generation: int
    lease_until: datetime


@dataclass(frozen=True)
class ReadAttempt:
    id: str = field(repr=False)
    merchant_id: UUID = field(repr=False)
    transaction_id: UUID = field(repr=False)
    generation: int
    code: Code
    order_id: str | None = field(repr=False)
    evidence: CorrelatedTransaction | None = field(repr=False)
    observed_at: datetime


@dataclass(frozen=True)
class ReconciliationResult:
    attempt: ReadAttempt = field(repr=False)
    receipt: PaymentReceipt | None = field(repr=False)
