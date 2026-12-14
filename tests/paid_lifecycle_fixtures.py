"""Synthetic provider closure and replacement invoices share native storage."""

from datetime import timedelta
from types import SimpleNamespace

from sui_bot.payments.issuance.repository import InvoiceIntents
from sui_bot.payments.issuance.service import InvoiceIssuer
from tests.invoice_fixtures import PARAMETERS, Creator, issue, result
from tests.reconciliation_fixtures import system
from tests.recovery_fixtures import observation
from tests.test_catalog_drafts import NOW
from tests.test_orders import snapshot
from tests.test_payment_evidence import OTHER, TRANSACTION, Reader


async def canceled(issuance):
    await issue(issuance)
    context = system(issuance, reader=Reader(observation(issuance, status="CANCELED")))
    outcome = await context.service.run(TRANSACTION)
    assert outcome.receipt is None
    return context


async def replacement(issuance, *, sent=False):
    requested_at = NOW + timedelta(seconds=2)
    order = await issuance.orders.ledger.reserve(
        issuance.orders.customer, "b" * 32, snapshot(), now=requested_at
    )
    intents = InvoiceIntents(issuance.orders.database)
    prepared = await intents.prepare(
        order.id, issuance.orders.customer, PARAMETERS, now=requested_at
    )

    class ReplacementCreator(Creator):
        async def create(self, request, *, content):
            self.calls.append((request, content))
            return result(transaction_id=OTHER)

    creator = ReplacementCreator()
    issuer = InvoiceIssuer(intents, creator, clock=lambda: NOW + timedelta(seconds=3))
    if sent:
        await issuer.issue(order.id, issuance.orders.customer)
    return SimpleNamespace(
        order=order,
        prepared=prepared,
        intents=intents,
        issuer=issuer,
        creator=creator,
        orders=issuance.orders,
    )


async def total(issuance, table):
    assert table in {
        "paid_order_obligations",
        "payment_receipts",
        "commercial_order_closures",
        "platega_reconciliation_reads",
        "payment_references",
    }
    async with (
        issuance.orders.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM " + table) as cursor,
    ):
        return (await cursor.fetchone())[0]
