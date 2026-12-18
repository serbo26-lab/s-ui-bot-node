"""Native SQL reconciliation preserves purchased facts without duplicate financial effects."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

import pytest

from sui_bot.features.models import Feature
from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.payments.issuance.models import CreationPhase, CreationUncertain
from sui_bot.payments.reconciliation.models import Code
from sui_bot.payments.reconciliation.repository import ReconciliationWork
from sui_bot.payments.reconciliation.service import ProviderReconciler
from sui_bot.storage.database import Database
from tests.invoice_fixtures import PARAMETERS, count, get, issue, result
from tests.invoice_fixtures import issuance as issuance
from tests.reconciliation_fixtures import enqueue, latest, system
from tests.recovery_fixtures import claim, observation
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_orders import reserve
from tests.test_payment_evidence import MERCHANT, OTHER, TRANSACTION, Reader
from tests.test_platega_client import settings as settings


async def test_issued_reference_is_enrolled_and_paid_without_receiving_any_callback(issuance):
    await issue(issuance)
    original = await get(issuance)
    context = system(issuance)
    before = await context.work.get(TRANSACTION)
    assert before.latest_event_id is None
    assert before.requested_generation == 1
    verified = await context.service.run()
    assert verified.attempt.code == Code.MATCHED
    assert verified.receipt.evidence.order_amount_minor == 9000
    assert verified.attempt.order_id == issuance.order.id
    assert verified.attempt.evidence.provider_status == "CONFIRMED"
    assert await latest(context, UUID(TRANSACTION)) == verified.attempt
    assert await get(issuance) == original
    assert await count(issuance, "payment_receipts") == 1
    assert await count(issuance, "commercial_order_holds") == 1
    after = await context.work.get(TRANSACTION)
    assert after.completed_generation == 1
    assert after.lease_token is None
    assert after.next_attempt_at == context.times[0] + timedelta(hours=6)
    assert await context.service.run() is None
    assert context.reader.calls == [UUID(TRANSACTION)]


@pytest.mark.parametrize(
    "status",
    [
        "PENDING",
        "FAILED",
        "CANCELED",
        "EXPIRED",
        "UNKNOWN",
        "DISPUTED",
        "CHARGEBACKED",
        "PARTIALLY_REFUNDED",
    ],
)
async def test_unpaid_status_applies_its_verified_closure_policy_and_retains_late_recovery(
    issuance, status
):
    await issue(issuance)
    context = system(issuance, reader=Reader(observation(issuance, status=status)))
    first = await context.service.run()
    assert first.attempt.code == Code.MATCHED
    assert first.receipt is None
    assert await count(issuance, "commercial_order_holds") == int(status != "CANCELED")
    assert await count(issuance, "payment_receipts") == 0
    scheduled = await context.work.get(TRANSACTION)
    assert scheduled.next_attempt_at > NOW
    assert scheduled.completed_generation == scheduled.requested_generation
    assert await context.service.run() is None
    context.times[0] = scheduled.next_attempt_at
    context.reader.value = observation(issuance)
    paid = await context.service.run()
    assert paid.receipt is not None
    assert await count(issuance, "payment_receipts") == 1
    assert len(context.reader.calls) == 2


async def test_parallel_processors_make_one_read_and_restart_does_not_repeat_before_due(issuance):
    await issue(issuance)
    context = system(issuance)
    values = await asyncio.gather(*(context.service.run(TRANSACTION) for _ in range(5)))
    assert sum(value is not None for value in values) == 1
    assert len(context.reader.calls) == 1
    restarted = ReconciliationWork(Database(context.work.database.path), MERCHANT)
    after_restart = ProviderReconciler(restarted, context.reader, clock=lambda: NOW)
    assert await after_restart.run(TRANSACTION) is None
    assert await count(issuance, "payment_receipts") == 1


async def test_lost_create_uses_get_payload_without_trusting_callback_money(issuance, settings):
    await claim(issuance, unknown=True)
    original = await get(issuance)
    await enqueue(issuance, settings, amount=1, currency="USD", payload="untrusted-order-hint")
    context = system(issuance)
    paid = await context.service.run()
    assert paid.receipt.reference.customer_ref == issuance.orders.customer
    assert paid.receipt.evidence.order_amount_minor == 9000
    assert paid.receipt.reference.expected.payload == issuance.prepared.request.payload
    assert await get(issuance) == original
    assert original.phase == CreationPhase.UNKNOWN
    assert original.invoice is None
    with pytest.raises(CreationUncertain):
        await issue(issuance)
    assert issuance.creator.calls == []


@pytest.mark.parametrize("prepared", [True, False])
async def test_unknown_or_unclaimed_order_is_retained_for_retry(issuance, settings, prepared):
    if not prepared:
        await claim(issuance)
    await enqueue(issuance, settings)
    reader = Reader(observation(issuance, payload="order:" + "b" * 32)) if not prepared else None
    context = system(issuance, reader=reader)
    failed = await context.service.run()
    assert failed.attempt.code == Code.UNMATCHED
    assert failed.receipt is None
    assert await count(issuance, "payment_references") == 0
    assert await count(issuance, "payment_receipts") == 0
    work = await context.work.get(TRANSACTION)
    assert work.completed_generation == 0
    assert work.next_attempt_at == context.times[0] + timedelta(seconds=10)


@pytest.mark.parametrize(
    "changes,code",
    [
        ({"id": UUID(OTHER)}, Code.TRANSACTION),
        ({"merchant_id": UUID(OTHER)}, Code.MERCHANT),
        ({"payload": "order:another"}, Code.PAYLOAD),
        ({"currency": "USD"}, Code.CURRENCY),
        ({"amount": Decimal("89.99")}, Code.AMOUNT),
        ({"amount": Decimal("90.01")}, Code.AMOUNT),
        ({"amount": True}, Code.DATA_INVALID),
    ],
)
async def test_mismatched_response_cannot_record_money(issuance, changes, code):
    await issue(issuance)
    context = system(issuance, reader=Reader(observation(issuance, **changes)))
    failed = await context.service.run()
    assert failed.attempt.code == code
    assert failed.attempt.evidence is None
    assert await count(issuance, "payment_receipts") == 0
    assert await count(issuance, "payment_references") == 1
    assert (await context.work.get(TRANSACTION)).completed_generation == 0


@pytest.mark.parametrize(
    "provider_code,code",
    [
        ("transport_error", Code.PROVIDER_TRANSPORT),
        ("unexpected_response", Code.PROVIDER_RESPONSE),
        ("protocol_error", Code.PROVIDER_PROTOCOL),
        ("response_too_large", Code.PROVIDER_SIZE),
        ("synthetic-private-diagnostic", Code.PROVIDER_ERROR),
    ],
)
async def test_provider_failures_are_paced_and_diagnostics_are_redacted(
    issuance, provider_code, code
):
    await issue(issuance)

    class FailedReader:
        async def transaction(self, transaction_id):
            raise PlategaError(provider_code)

    context = system(issuance, reader=FailedReader())
    first = await context.service.run()
    assert first.attempt.code == code
    assert "synthetic-private-diagnostic" not in repr(first.attempt)
    assert await context.service.run() is None
    job = await context.work.get(TRANSACTION)
    assert job.failure_streak == 1
    assert job.next_attempt_at == context.times[0] + timedelta(seconds=10)
    context.times[0] = job.next_attempt_at
    await context.service.run()
    next_due = (await context.work.get(TRANSACTION)).next_attempt_at
    assert next_due == context.times[0] + timedelta(seconds=20)
    assert await count(issuance, "payment_receipts") == 0


async def test_buyer_fee_is_separate_and_later_dispute_keeps_original_money(issuance):
    await issue(issuance)
    observed = observation(
        issuance, amount=Decimal("101"), commission=Decimal("11"), commission_type=0
    )
    context = system(issuance, reader=Reader(observed))
    first = await context.service.run()
    assert first.receipt.evidence.order_amount_minor == 9000
    assert first.receipt.evidence.received_amount_minor == 10100
    context.times[0] = (await context.work.get(TRANSACTION)).next_attempt_at
    context.reader.value = observed.model_copy(update={"status": "DISPUTED"})
    dispute = await context.service.run()
    assert dispute.receipt == first.receipt
    assert dispute.attempt.evidence.provider_status == "DISPUTED"
    assert await count(issuance, "payment_receipts") == 1


async def test_reference_without_a_creation_intent_uses_its_own_frozen_owner(issuance):
    other = await reserve(issuance.orders, customer=issuance.orders.other, request="b" * 32)
    await issuance.payments.register(other.id, issuance.orders.other, OTHER, MERCHANT, now=NOW)
    observed = observation(issuance, id=UUID(OTHER), payload="order:" + other.id)
    context = system(issuance, reader=Reader(observed))
    paid = await context.service.run(OTHER)
    assert paid.receipt.reference.order_id == other.id
    assert paid.receipt.reference.customer_ref == issuance.orders.other


async def test_existing_invoice_is_never_replaced_by_a_callback_uuid(issuance, settings):
    await claim(issuance)
    await issuance.intents.complete(
        issuance.order.id, issuance.orders.customer, result(transaction_id=OTHER), now=NOW
    )
    await enqueue(issuance, settings)
    context = system(issuance)
    failed = await context.service.run(TRANSACTION)
    assert failed.attempt.code == Code.REFERENCE_CONFLICT
    original = await issuance.payments.reference(issuance.order.id, issuance.orders.customer)
    assert original.expected.transaction_id == UUID(OTHER)
    assert await count(issuance, "payment_receipts") == 0


async def test_unknown_attempt_for_a_different_frozen_merchant_is_not_adopted(issuance, settings):
    other = await reserve(issuance.orders, customer=issuance.orders.other, request="b" * 32)
    await issuance.intents.prepare(
        other.id, issuance.orders.other, replace(PARAMETERS, merchant_id=OTHER), now=NOW
    )
    await issuance.intents.claim(other.id, issuance.orders.other, now=NOW)
    await enqueue(issuance, settings)
    context = system(issuance, reader=Reader(observation(issuance, payload="order:" + other.id)))
    assert (await context.service.run()).attempt.code == Code.MERCHANT
    assert await count(issuance, "payment_references") == 0


async def test_disabled_new_sales_does_not_suppress_existing_money(issuance):
    await issue(issuance)
    current = await issuance.orders.policy.get()
    await issuance.orders.policy.configure(
        Feature.CATALOG, False, expected_revision=current.revision
    )
    context = system(issuance)
    assert (await context.service.run()).receipt is not None


async def test_cumulative_adjustments_require_correlated_exact_evidence(issuance):
    await issue(issuance)
    context = system(issuance)
    original = await context.service.run()
    for status, amount in [
        ("DISPUTED", "90"),
        ("PARTIALLY_REFUNDED", "10"),
        ("PARTIALLY_REFUNDED", "10"),
        ("PARTIALLY_REFUNDED", "5"),
        ("CHARGEBACKED", "80"),
        ("CHARGEBACKED", "90"),
        ("CHARGEBACKED", "90"),
        ("PENDING", None),
    ]:
        context.times[0] += timedelta(days=1)
        context.reader.value = observation(issuance, status=status, refunded_amount=amount)
        result = await context.service.run()
        assert result.receipt == original.receipt
    async with (
        context.work.database.connect() as conn,
        conn.execute("SELECT state,cumulative,delta FROM payment_adjustments ORDER BY id") as cur,
    ):
        assert [tuple(r) for r in await cur.fetchall()] == [
            ("disputed", 0, 0),
            ("partial", 1000, 1000),
            ("review", 1000, 0),
            ("full", 9000, 8000),
        ]
