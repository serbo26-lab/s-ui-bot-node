"""Exact order verification, including the established narrow buyer-fee rule."""

import hmac
from decimal import ROUND_CEILING, Decimal, localcontext

from sui_bot.integrations.platega.errors import PaymentConflict
from sui_bot.integrations.platega.models import (
    CorrelatedTransaction,
    ExpectedPayment,
    Transaction,
    VerifiedPayment,
)


def verify_payment(expected: ExpectedPayment, observed: Transaction) -> VerifiedPayment:
    matched = correlate_transaction(expected, observed)
    if matched.provider_status != "CONFIRMED":
        raise PaymentConflict("status")
    return VerifiedPayment.model_validate(matched.model_dump(exclude={"provider_status"}))


def correlate_transaction(
    expected: ExpectedPayment, observed: Transaction
) -> CorrelatedTransaction:
    # Validate model copies too; callers cannot bypass invariants with model_copy(update=...).
    expected = ExpectedPayment.model_validate(expected)
    observed = Transaction.model_validate(observed)
    comparisons = (
        (observed.id == expected.transaction_id, "transaction"),
        (observed.merchant_id == expected.merchant_id, "merchant"),
        (hmac.compare_digest(observed.payload.encode(), expected.payload.encode()), "payload"),
        (observed.currency == "RUB", "currency"),
    )
    for matches, reason in comparisons:
        if not matches:
            raise PaymentConflict(reason)
    _check_settlement(observed)
    with localcontext() as context:
        context.prec = 96
        base = Decimal(expected.amount_minor) / 100
        fee, rounding = _customer_fee(base, observed)
        return CorrelatedTransaction(
            transaction_id=expected.transaction_id,
            merchant_id=expected.merchant_id,
            payload=expected.payload,
            order_amount_minor=expected.amount_minor,
            received_amount_minor=_minor(observed.amount),
            customer_fee_minor=_minor(fee),
            rounding_minor=_minor(rounding),
            provider_status=observed.status,
        )


def _check_settlement(value: Transaction) -> None:
    # Optional provider totals may be absent, but cannot contradict a final status.
    if value.status == "CONFIRMED":
        if (
            value.paid_amount not in (None, value.amount)
            or value.pending_amount
            or value.refunded_amount
        ):
            raise PaymentConflict("amount")
    elif value.status == "CANCELED" and (value.paid_amount or value.refunded_amount):
        raise PaymentConflict("amount")


def _minor(amount: Decimal) -> int:
    value = amount * 100
    if value != value.to_integral_value():
        raise PaymentConflict("amount")
    return int(value)


def _customer_fee(base: Decimal, value: Transaction) -> tuple[Decimal, Decimal]:
    if value.amount == base:
        if value.commission_type == 0 and value.commission:
            raise PaymentConflict("amount")
        return Decimal(0), Decimal(0)
    fee = value.commission
    if value.amount <= base or value.commission_type != 0 or fee is None or fee <= 0:
        raise PaymentConflict("amount")
    if value.amount - fee == base:
        return fee, Decimal(0)
    if (
        value.payment_method == "SBPQR"
        and value.paid_amount == value.amount
        and value.pending_amount == 0
        and value.amount == value.amount.to_integral_value()
        and fee * 100 == (fee * 100).to_integral_value()
        and value.amount == (base + fee).to_integral_value(rounding=ROUND_CEILING)
    ):
        return fee, value.amount - base - fee
    raise PaymentConflict("amount")
