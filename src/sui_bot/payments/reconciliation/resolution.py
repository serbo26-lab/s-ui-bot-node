"""Resolve expectations from immutable local facts, never callback price or identity."""

import re
from dataclasses import dataclass, field

import aiosqlite

from sui_bot.integrations.platega.errors import PaymentConflict
from sui_bot.integrations.platega.models import ExpectedPayment, Transaction
from sui_bot.payments import attempts
from sui_bot.payments import store as payments
from sui_bot.payments.reconciliation.models import Claim


class Unmatched(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Provider transaction has no admitted local order")


@dataclass(frozen=True)
class Target:
    order_id: str = field(repr=False)
    customer_ref: str = field(repr=False)
    expected: ExpectedPayment = field(repr=False)


async def resolve(
    connection: aiosqlite.Connection, selected: Claim, observed: Transaction
) -> Target:
    if observed.id != selected.transaction_id:
        raise PaymentConflict("transaction")
    if observed.merchant_id != selected.merchant_id:
        raise PaymentConflict("merchant")
    reference = await payments.by_transaction(
        connection, selected.merchant_id, selected.transaction_id
    )
    if reference is not None:
        return Target(reference.order_id, reference.customer_ref, reference.expected)
    match = re.fullmatch(r"order:([0-9a-f]{32})", observed.payload)
    if match is None:
        raise Unmatched()
    order_id = match.group(1)
    async with connection.execute(
        "SELECT customer_ref FROM commercial_orders WHERE id=?", (order_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise Unmatched()
    expected = await attempts.expected(
        connection, order_id, row["customer_ref"], selected.transaction_id
    )
    if expected is None:
        raise Unmatched()
    if expected.merchant_id != selected.merchant_id:
        raise PaymentConflict("merchant")
    return Target(order_id, row["customer_ref"], expected)
