"""Financial knowledge grants no invoice, entitlement or navigation permission."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sui_bot.orders.application.models import Application
from sui_bot.orders.closure.models import OrderClosure
from sui_bot.orders.models import Order
from sui_bot.payments.issuance.models import CreationIntent, CreationPhase
from sui_bot.payments.models import PaymentReceipt, PaymentReference
from sui_bot.payments.obligations.models import PaidObligation
from sui_bot.payments.reconciliation.models import ReadAttempt
from sui_bot.payments.recovery.models import RecoveryObservation
from sui_bot.payments.refunds import Adjustment


class PaymentKnowledge(StrEnum):
    NO_CHARGE = "no_charge"
    NOT_REQUESTED = "not_requested"
    OUTCOME_UNKNOWN = "outcome_unknown"
    TRANSACTION_KNOWN = "transaction_known"
    MONEY_VERIFIED = "money_verified"


@dataclass(frozen=True)
class FinancialOrder:
    order: Order = field(repr=False)
    creation: CreationIntent | None = field(repr=False)
    reference: PaymentReference | None = field(repr=False)
    last_recovery: RecoveryObservation | None = field(repr=False)
    receipt: PaymentReceipt | None = field(repr=False)
    held: bool
    last_reconciliation: ReadAttempt | None = field(default=None, repr=False)
    closure: OrderClosure | None = field(default=None, repr=False)
    obligation: PaidObligation | None = field(default=None, repr=False)
    application: Application | None = field(default=None, repr=False)

    reviewed_change: bool = False
    manual_at: datetime | None = field(default=None, repr=False)
    manual_actor: int | None = field(default=None, repr=False)

    adjustment: Adjustment | None = None
    refunded_before_service: bool = False
    expired_change: bool = False
    dismissed: bool = False
    settlement_review: bool = False
    verification_conflict: bool = False

    @property
    def knowledge(self) -> PaymentKnowledge:
        if self.receipt is not None:
            return PaymentKnowledge.MONEY_VERIFIED
        if self.reference is not None:
            return PaymentKnowledge.TRANSACTION_KNOWN
        if self.order.snapshot.charge.amount_minor == 0:
            return PaymentKnowledge.NO_CHARGE
        if self.creation is not None and self.creation.phase in {
            CreationPhase.REQUESTED,
            CreationPhase.UNKNOWN,
        }:
            return PaymentKnowledge.OUTCOME_UNKNOWN
        return PaymentKnowledge.NOT_REQUESTED
