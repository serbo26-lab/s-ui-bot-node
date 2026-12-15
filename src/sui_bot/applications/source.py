"""One checked SQL snapshot supplies the original paid request to every operation."""

from dataclasses import dataclass, field

import aiosqlite

from sui_bot.applications.models import ApplicationUnpaid, PreparedApplication
from sui_bot.applications.repository import existing
from sui_bot.orders import store as orders
from sui_bot.payments.models import PaymentReference
from sui_bot.payments.reading import store as finance
from sui_bot.payments.reading.models import FinancialOrder
from sui_bot.storage.errors import StoredDataError


@dataclass(frozen=True)
class PaidSource:
    prepared: PreparedApplication = field(repr=False)
    facts: FinancialOrder = field(repr=False)
    reference: PaymentReference = field(repr=False)


async def load(connection: aiosqlite.Connection, order_id: str, customer_ref: str) -> PaidSource:
    order = await orders.get(connection, order_id, customer_ref)
    facts = await finance.read(connection, order)
    if facts.receipt is None or facts.obligation is None or facts.reference is None:
        raise ApplicationUnpaid()
    prepared = await existing(connection, order, facts.obligation)
    if prepared is None:
        raise StoredDataError("Native application has no durable paid attempt")
    return PaidSource(prepared, facts, facts.reference)
