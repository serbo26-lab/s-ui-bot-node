"""Shared invented invoice fixtures and controlled creator ports."""

from datetime import timedelta
from types import SimpleNamespace

import pytest

from sui_bot.integrations.platega.creation import CreatedInvoice
from sui_bot.payments.issuance.models import (
    InvoiceParameters,
)
from sui_bot.payments.issuance.repository import InvoiceIntents
from sui_bot.payments.issuance.service import InvoiceIssuer
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_orders import reserve
from tests.test_payment_evidence import MERCHANT, TRANSACTION

CHECKOUT = "https://checkout.example.test/?id=synthetic-secret"
PARAMETERS = InvoiceParameters(
    merchant_id=MERCHANT,
    description="Rendered SQL invoice description",
    return_url="https://bot.example.test/return",
    failed_url="https://bot.example.test/failed",
)


def result(**changes):
    original = CreatedInvoice(
        transaction_id=TRANSACTION, checkout_url=CHECKOUT, status="PENDING", expires_in_seconds=900
    )
    return original.model_copy(update=changes)


class Creator:
    def __init__(self):
        self.calls = []

    async def create(self, request, *, content):
        self.calls.append((request, content))
        return result()


@pytest.fixture
async def issuance(orders):
    order = await reserve(orders)
    intents = InvoiceIntents(orders.database)
    prepared = await intents.prepare(order.id, orders.customer, PARAMETERS, now=NOW)
    creator = Creator()
    return SimpleNamespace(
        orders=orders,
        order=order,
        intents=intents,
        prepared=prepared,
        creator=creator,
        issuer=InvoiceIssuer(intents, creator, clock=lambda: NOW + timedelta(seconds=1)),
        payments=PaymentEvidenceLedger(orders.database),
    )


async def get(issuance):
    return await issuance.intents.get(issuance.order.id, issuance.orders.customer)


async def issue(issuance, issuer=None):
    return await (issuer or issuance.issuer).issue(issuance.order.id, issuance.orders.customer)


async def count(issuance, table):
    assert table in {
        "invoice_creation_intents",
        "payment_references",
        "payment_receipts",
        "commercial_order_holds",
    }
    async with (
        issuance.orders.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM " + table) as cursor,
    ):
        return (await cursor.fetchone())[0]
