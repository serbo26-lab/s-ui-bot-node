"""Verified canceled invoices retain late money and block rebilling unresolved rights."""

from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.orders.closure.models import OrderClosureUnsafe
from sui_bot.orders.closure.service import LocalOrderClosure
from sui_bot.payments.issuance.models import CreationPhase
from sui_bot.payments.obligations.models import PaidObligationConflict
from sui_bot.payments.reading.models import PaymentKnowledge
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.payments.reconciliation.models import Code
from sui_bot.storage.errors import StoredDataError
from tests.invoice_fixtures import get, issue
from tests.invoice_fixtures import issuance as issuance
from tests.paid_lifecycle_fixtures import canceled, replacement, total
from tests.reconciliation_fixtures import enqueue, system
from tests.recovery_fixtures import observation, recover
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_orders import reserve
from tests.test_payment_evidence import OTHER, TRANSACTION, Reader
from tests.test_platega_client import settings as settings


async def view(issuance):
    return await FinancialOrders(issuance.orders.database).get(
        issuance.order.id, issuance.orders.customer
    )


async def late_payment(issuance, context):
    pending = await context.work.get(TRANSACTION)
    context.times[0] = pending.next_attempt_at
    context.reader.value = observation(issuance)
    return await context.service.run(TRANSACTION)


async def test_canceled_get_closes_only_its_unpaid_hold_and_allows_another_invoice(issuance):
    context = await canceled(issuance)
    original = await get(issuance)
    current = await view(issuance)
    assert current.knowledge == PaymentKnowledge.TRANSACTION_KNOWN
    assert current.receipt is None
    assert current.closure.reason == "provider_canceled"
    assert current.closure.actor_id is None
    assert current.closure.provider_read_id == current.last_reconciliation.id
    queued = await context.work.get(TRANSACTION)
    assert queued.completed_generation == queued.requested_generation
    assert queued.lease_token is None
    assert not current.held
    assert current.obligation is None
    next_invoice = await replacement(issuance, sent=True)
    assert len(next_invoice.creator.calls) == 1
    assert (
        await issuance.orders.ledger.active(issuance.orders.customer)
    ).id == next_invoice.order.id
    assert await get(issuance) == original


async def test_late_money_keeps_newer_hold_and_has_one_stable_application_identity(issuance):
    context = await canceled(issuance)
    closed = (await view(issuance)).closure
    next_invoice = await replacement(issuance)
    result = await late_payment(issuance, context)
    current = await view(issuance)
    assert current.receipt == result.receipt
    assert current.knowledge == PaymentKnowledge.MONEY_VERIFIED
    assert current.closure == closed
    assert current.obligation.order_id == issuance.order.id
    assert current.obligation.operation_id == issuance.order.id
    assert current.obligation.created_at == result.receipt.verified_at
    assert await total(issuance, "payment_receipts") == 1
    assert await total(issuance, "paid_order_obligations") == 1
    assert (
        await issuance.orders.ledger.active(issuance.orders.customer)
    ).id == next_invoice.order.id
    pending = await context.work.get(TRANSACTION)
    context.times[0] = pending.next_attempt_at
    assert (await context.service.run(TRANSACTION)).receipt == result.receipt
    assert (await view(issuance)).obligation == current.obligation


async def test_late_money_blocks_prepared_replacement_before_any_provider_post(issuance):
    context = await canceled(issuance)
    next_invoice = await replacement(issuance)
    await late_payment(issuance, context)
    with pytest.raises(PaidObligationConflict):
        await next_invoice.issuer.issue(next_invoice.order.id, issuance.orders.customer)
    assert next_invoice.creator.calls == []
    assert (
        await next_invoice.intents.get(next_invoice.order.id, issuance.orders.customer)
    ).phase == CreationPhase.PREPARED
    # Its still-unsent sibling can close, but that cannot resolve the older paid obligation.
    await LocalOrderClosure(issuance.orders.database).abandon(
        100, next_invoice.order.id, now=context.times[0]
    )
    with pytest.raises(PaidObligationConflict):
        await reserve(issuance.orders, request="c" * 32)
    other = await reserve(issuance.orders, customer=issuance.orders.other)
    assert other.customer_ref == issuance.orders.other


async def test_already_sent_sibling_and_old_late_payment_are_both_preserved(issuance):
    context = await canceled(issuance)
    next_invoice = await replacement(issuance, sent=True)
    old_paid = await late_payment(issuance, context)
    context.reader.value = observation(next_invoice, id=OTHER)
    new_paid = await context.service.run(OTHER)
    assert old_paid.receipt.reference.order_id == issuance.order.id
    assert new_paid.receipt.reference.order_id == next_invoice.order.id
    assert await total(issuance, "payment_receipts") == 2
    assert await total(issuance, "paid_order_obligations") == 2
    assert (
        await issuance.orders.ledger.active(issuance.orders.customer)
    ).id == next_invoice.order.id
    assert len(next_invoice.creator.calls) == 1


async def test_new_callback_during_negative_get_retains_hold_until_fresh_reconciliation(
    issuance, settings
):
    await issue(issuance)
    seen = []

    class ReaderWithNewSignal:
        async def transaction(self, transaction_id):
            if not seen:
                seen.append(True)
                await enqueue(issuance, settings, status="CONFIRMED")
                return observation(issuance, status="CANCELED")
            return observation(issuance)

    context = system(issuance, reader=ReaderWithNewSignal())
    first = await context.service.run(TRANSACTION)
    assert first.receipt is None
    current = await view(issuance)
    assert current.closure is None
    assert current.held
    pending = await context.work.get(TRANSACTION)
    assert pending.requested_generation == 2
    assert pending.completed_generation == 1
    context.times[0] = pending.next_attempt_at
    second = await context.service.run(TRANSACTION)
    assert second.receipt is not None
    assert (await view(issuance)).closure is None
    assert await total(issuance, "paid_order_obligations") == 1


async def test_negative_callback_cannot_close_a_provider_pending_invoice(issuance, settings):
    await issue(issuance)
    await enqueue(issuance, settings, status="CANCELED")
    context = system(issuance, reader=Reader(observation(issuance, status="PENDING")))
    await context.service.run(TRANSACTION)
    current = await view(issuance)
    assert current.closure is None
    assert current.held
    assert current.receipt is None


@pytest.mark.parametrize(
    "status",
    ["PENDING", "FAILED", "EXPIRED", "UNKNOWN", "DISPUTED", "CHARGEBACKED", "PARTIALLY_REFUNDED"],
)
async def test_only_the_documented_unpaid_status_authorizes_provider_closure(issuance, status):
    await issue(issuance)
    context = system(issuance, reader=Reader(observation(issuance, status=status)))
    assert (await context.service.run(TRANSACTION)).attempt.code == Code.MATCHED
    current = await view(issuance)
    assert current.closure is None
    assert current.held
    assert current.receipt is None


async def test_repeated_cancellation_preserves_original_proof_and_a_newer_hold(issuance):
    context = await canceled(issuance)
    original = (await view(issuance)).closure
    next_invoice = await replacement(issuance)
    pending = await context.work.get(TRANSACTION)
    context.times[0] = pending.next_attempt_at
    await context.service.run(TRANSACTION)
    assert (await view(issuance)).closure == original
    assert await total(issuance, "commercial_order_closures") == 1
    assert (
        await issuance.orders.ledger.active(issuance.orders.customer)
    ).id == next_invoice.order.id


async def test_a_later_canceled_read_cannot_close_already_verified_money(issuance):
    await issue(issuance)
    context = system(issuance)
    first = await context.service.run(TRANSACTION)
    pending = await context.work.get(TRANSACTION)
    context.times[0] = pending.next_attempt_at
    context.reader.value = observation(issuance, status="CANCELED")
    second = await context.service.run(TRANSACTION)
    assert second.receipt == first.receipt
    current = await view(issuance)
    assert current.closure is None
    assert current.held
    assert current.obligation is not None


async def test_manual_recovery_enrolls_late_paid_rights_without_a_fake_system_actor(issuance):
    await canceled(issuance)
    next_invoice = await replacement(issuance)
    recovery_time = NOW + timedelta(seconds=10)
    recovered = await recover(issuance, now=recovery_time)
    current = await view(issuance)
    assert current.receipt == recovered.receipt
    assert current.obligation.operation_id == issuance.order.id
    assert current.last_recovery.actor_id == 300
    assert current.closure.actor_id is None
    assert (
        await issuance.orders.ledger.active(issuance.orders.customer)
    ).id == next_invoice.order.id


async def test_manual_negative_observation_does_not_skip_the_fenced_provider_path(issuance):
    await issue(issuance)
    await recover(issuance, reader=Reader(observation(issuance, status="CANCELED")))
    assert (await view(issuance)).closure is None
    assert (await view(issuance)).held
    context = system(issuance, reader=Reader(observation(issuance, status="CANCELED")))
    await context.service.run(TRANSACTION)
    assert (await view(issuance)).closure.reason == "provider_canceled"


async def test_local_cancel_cannot_impersonate_a_provider_closed_order(issuance):
    await canceled(issuance)
    service = LocalOrderClosure(issuance.orders.database)
    with pytest.raises(OrderClosureUnsafe):
        await service.abandon(100, issuance.order.id, now=NOW)


async def test_failed_release_rolls_back_closure_and_provider_observation(issuance):
    await issue(issuance)
    context = system(issuance, reader=Reader(observation(issuance, status="CANCELED")))
    async with issuance.orders.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_provider_release BEFORE DELETE ON commercial_order_holds "
            "BEGIN SELECT RAISE(ABORT,'Synthetic release failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError):
        await context.service.run(TRANSACTION)
    assert await total(issuance, "commercial_order_closures") == 0
    assert await total(issuance, "platega_reconciliation_reads") == 0
    assert (await view(issuance)).held
    failed = await context.work.get(TRANSACTION)
    async with issuance.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER reject_provider_release")
    context.times[0] = failed.lease_until + timedelta(seconds=1)
    await context.service.run(TRANSACTION)
    assert not (await view(issuance)).held


@pytest.mark.parametrize("source", ["provider", "manual"])
async def test_failed_obligation_enrollment_rolls_back_money_and_all_new_read_history(
    issuance, source
):
    await issue(issuance)
    context = system(issuance)
    async with issuance.orders.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_obligation BEFORE INSERT ON paid_order_obligations "
            "BEGIN SELECT RAISE(ABORT,'Synthetic obligation failure'); END"
        )
    operation = context.service.run if source == "provider" else lambda: recover(issuance)
    with pytest.raises(aiosqlite.IntegrityError):
        await operation()
    assert await total(issuance, "payment_receipts") == 0
    assert await total(issuance, "paid_order_obligations") == 0
    assert await total(issuance, "platega_reconciliation_reads") == 0
    assert (await view(issuance)).last_recovery is None
    assert (await view(issuance)).held


async def test_missing_obligation_is_visible_corruption_and_does_not_reopen_billing(issuance):
    context = await canceled(issuance)
    await late_payment(issuance, context)
    async with issuance.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER paid_obligation_no_delete")
        await connection.execute("DELETE FROM paid_order_obligations")
    repository = FinancialOrders(issuance.orders.database)
    with pytest.raises(StoredDataError, match="no durable application obligation"):
        await repository.get(issuance.order.id, issuance.orders.customer)
    with pytest.raises(PaidObligationConflict):
        await reserve(issuance.orders, request="b" * 32)
