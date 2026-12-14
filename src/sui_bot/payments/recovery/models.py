"""An observation retains provider state without inventing checkout or applied access."""

from dataclasses import dataclass, field
from datetime import datetime

from sui_bot.integrations.platega.models import CorrelatedTransaction
from sui_bot.payments.models import PaymentReceipt, PaymentReference


class RecoveryUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The payment recovery operation is unavailable")


@dataclass(frozen=True)
class RecoveryObservation:
    id: int
    order_id: str = field(repr=False)
    evidence: CorrelatedTransaction = field(repr=False)
    actor_id: int = field(repr=False)
    observed_at: datetime


@dataclass(frozen=True)
class RecoveryResult:
    reference: PaymentReference = field(repr=False)
    observation: RecoveryObservation = field(repr=False)
    receipt: PaymentReceipt | None = field(repr=False)
