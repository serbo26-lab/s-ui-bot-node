"""Checked provider observations and money receipts cannot change owner or paid truth."""

import hashlib
import json
from uuid import UUID

import aiosqlite
import pytest

from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.integrations.platega.verification import verify_payment
from sui_bot.payments import store as payments
from sui_bot.payments.models import PaymentReferenceConflict
from sui_bot.payments.reading.models import PaymentKnowledge
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.payments.reconciliation import observations
from sui_bot.payments.reconciliation.models import Code
from tests.invoice_fixtures import count, issue
from tests.invoice_fixtures import issuance as issuance
from tests.reconciliation_fixtures import system
from tests.recovery_fixtures import observation
from tests.test_orders import orders as orders
from tests.test_payment_evidence import OTHER, TRANSACTION


@pytest.mark.parametrize(
    "field,value",
    [
        ("transaction_id", UUID(OTHER)),
        ("merchant_id", UUID(OTHER)),
        ("payload", "order:another"),
        ("order_amount_minor", 1),
    ],
)
async def test_shared_money_record_boundary_rejects_a_mismatched_reference(issuance, field, value):
    await issue(issuance)
    reference = await issuance.payments.reference(issuance.order.id, issuance.orders.customer)
    verified = verify_payment(reference.expected, observation(issuance))
    invalid = verified.model_copy(update={field: value})
    async with issuance.orders.database.transaction() as connection:
        with pytest.raises(PaymentReferenceConflict):
            await payments.record(connection, reference, invalid, reference.created_at)
    assert await count(issuance, "payment_receipts") == 0


@pytest.mark.parametrize("corruption", ["hash", "identity"])
async def test_provider_read_decoder_rejects_invalid_hash_or_transaction_identity(
    issuance, corruption
):
    await issue(issuance)
    context = system(issuance)
    await context.service.run()
    async with (
        context.work.database.connect() as connection,
        connection.execute("SELECT * FROM platega_reconciliation_reads") as cursor,
    ):
        row = dict(await cursor.fetchone())
    if corruption == "hash":
        row["evidence_hash"] = "f" * 64
    else:
        row["transaction_id"] = OTHER
    with pytest.raises(RuntimeError, match="Stored provider read"):
        observations.decode(row)


async def test_rehashed_wrong_purchased_amount_cannot_become_displayed_order_truth(issuance):
    await issue(issuance)
    context = system(issuance)
    await context.service.run()
    async with context.work.database.transaction() as connection:
        await connection.execute("DROP TRIGGER platega_read_no_update")
        async with connection.execute(
            "SELECT evidence_json FROM platega_reconciliation_reads"
        ) as cursor:
            data = json.loads((await cursor.fetchone())[0])
        data["order_amount_minor"] = 1
        encoded = json.dumps(data)
        await connection.execute(
            "UPDATE platega_reconciliation_reads SET evidence_json=?,evidence_hash=?",
            (encoded, hashlib.sha256(encoded.encode()).hexdigest()),
        )
    repository = FinancialOrders(context.work.database)
    with pytest.raises(RuntimeError, match="Stored provider observation differs"):
        await repository.get(issuance.order.id, issuance.orders.customer)


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM platega_reconciliation_reads",
        "UPDATE platega_reconciliation_reads SET generation=generation+1",
    ],
)
async def test_provider_read_audit_rejects_native_update_and_delete(issuance, statement):
    await issue(issuance)
    context = system(issuance)
    await context.service.run()
    async with context.work.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute(statement)


async def test_later_transport_failure_returns_and_preserves_known_verified_money(issuance):
    await issue(issuance)
    context = system(issuance)
    paid = await context.service.run()
    context.times[0] = (await context.work.get(TRANSACTION)).next_attempt_at

    class FailedReader:
        async def transaction(self, transaction_id):
            raise PlategaError("transport_error")

    context.service.reader = FailedReader()
    result = await context.service.run()
    assert result.attempt.code == Code.PROVIDER_TRANSPORT
    assert result.receipt == paid.receipt
    frame = await FinancialOrders(context.work.database).get(
        issuance.order.id, issuance.orders.customer
    )
    assert frame.knowledge == PaymentKnowledge.MONEY_VERIFIED
    assert frame.last_reconciliation == result.attempt
    assert frame.receipt == paid.receipt
