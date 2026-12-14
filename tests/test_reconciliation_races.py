"""Durable claims, callbacks, cancellation and commit interruption cannot duplicate money."""

import asyncio
from datetime import timedelta
from uuid import UUID

import aiosqlite
import pytest

from sui_bot.integrations.platega.verification import correlate_transaction, verify_payment
from sui_bot.payments.inbox.repository import CallbackInbox
from sui_bot.payments.reading.models import PaymentKnowledge
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.payments.reconciliation import observations, processing, resolution
from sui_bot.payments.reconciliation.models import Code, LeaseLost
from tests.callback_fixtures import receive
from tests.invoice_fixtures import count, issue
from tests.invoice_fixtures import issuance as issuance
from tests.reconciliation_fixtures import enqueue, system
from tests.recovery_fixtures import claim, observation
from tests.test_orders import orders as orders
from tests.test_payment_evidence import OTHER, TRANSACTION, Reader
from tests.test_platega_client import SECRET
from tests.test_platega_client import settings as settings


async def test_callback_arriving_during_get_survives_the_old_generation_commit(issuance, settings):
    await issue(issuance)
    sent = False

    class SignalingReader:
        async def transaction(self, transaction_id):
            nonlocal sent
            if not sent:
                sent = True
                await enqueue(issuance, settings)
            return observation(issuance)

    context = system(issuance, reader=SignalingReader())
    first = await context.service.run()
    job = await context.work.get(TRANSACTION)
    assert job.requested_generation == 2
    assert job.completed_generation == 1
    assert job.next_attempt_at == context.times[0] + timedelta(seconds=5)
    assert await context.service.run() is None
    context.times[0] = job.next_attempt_at
    second = await context.service.run()
    assert second.receipt == first.receipt
    after = await context.work.get(TRANSACTION)
    assert after.completed_generation == 2
    assert await count(issuance, "payment_receipts") == 1


async def test_callback_wakes_a_long_poll_but_preserves_the_minimum_read_spacing(
    issuance, settings
):
    await issue(issuance)
    context = system(issuance)
    await context.service.run()
    initial_time = context.times[0]
    inbox = CallbackInbox(issuance.orders.database, settings.credentials())
    context.times[0] += timedelta(seconds=1)
    await receive(inbox, now=context.times[0])
    job = await context.work.get(TRANSACTION)
    assert job.next_attempt_at == initial_time + timedelta(seconds=5)
    assert await context.service.run() is None
    context.times[0] = job.next_attempt_at
    assert (await context.service.run()).receipt is not None
    assert len(context.reader.calls) == 2


async def test_cancelled_get_keeps_its_claim_until_expiry_and_restart_recovers(issuance):
    await issue(issuance)
    entered = asyncio.Event()

    class WaitingReader:
        async def transaction(self, transaction_id):
            entered.set()
            await asyncio.Future()

    context = system(issuance, reader=WaitingReader())
    task = asyncio.create_task(context.service.run())
    await asyncio.wait_for(entered.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    claimed = await context.work.get(TRANSACTION)
    assert claimed.lease_token is not None
    context.service.reader = Reader(observation(issuance))
    assert await context.service.run() is None
    context.times[0] = claimed.lease_until + timedelta(seconds=1)
    paid = await context.service.run()
    assert paid.receipt is not None
    assert (await context.work.get(TRANSACTION)).attempt_count == 2
    assert await count(issuance, "payment_receipts") == 1


async def test_reclaimed_work_fences_the_old_reader_before_any_financial_write(issuance):
    await issue(issuance)
    context = system(issuance)
    old = await context.work.claim(now=context.times[0])
    context.times[0] = old.lease_until + timedelta(seconds=1)
    current = await context.work.claim(now=context.times[0])
    observed = observation(issuance)
    async with context.work.database.connect() as connection:
        target = await resolution.resolve(connection, old, observed)
    matched = correlate_transaction(target.expected, observed)
    money = verify_payment(target.expected, observed)
    with pytest.raises(LeaseLost):
        await processing.matched(
            context.work.database, old, target, observed, matched, money, context.times[0]
        )
    assert await count(issuance, "payment_receipts") == 0
    assert (await context.work.get(TRANSACTION)).lease_token == current.token
    applied = await processing.matched(
        context.work.database, current, target, observed, matched, money, context.times[0]
    )
    assert applied.receipt is not None
    assert await count(issuance, "payment_receipts") == 1


@pytest.mark.parametrize("unknown", [False, True])
async def test_failure_after_money_and_audit_inserts_rolls_back_both_and_recovers(
    issuance, settings, monkeypatch, unknown
):
    if unknown:
        await claim(issuance, unknown=True)
        await enqueue(issuance, settings)
    else:
        await issue(issuance)
    context = system(issuance)
    original = observations.record

    async def fail_after_record(*args, **kwargs):
        await original(*args, **kwargs)
        raise aiosqlite.OperationalError("synthetic commit interruption")

    with monkeypatch.context() as failed:
        failed.setattr(observations, "record", fail_after_record)
        with pytest.raises(aiosqlite.OperationalError, match="synthetic commit interruption"):
            await context.service.run()
    assert await count(issuance, "payment_receipts") == 0
    assert await count(issuance, "payment_references") == int(not unknown)
    async with (
        context.work.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM platega_reconciliation_reads") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0
    job = await context.work.get(TRANSACTION)
    assert job.lease_token is not None
    context.times[0] = job.lease_until + timedelta(seconds=1)
    assert (await context.service.run()).receipt is not None
    assert await count(issuance, "payment_receipts") == 1


async def test_damaged_frozen_request_has_a_durable_integrity_diagnostic(issuance, settings):
    await claim(issuance)
    await enqueue(issuance, settings)
    async with issuance.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER invoice_intent_request_immutable")
        await connection.execute("DROP TRIGGER invoice_intent_phase_guard")
        await connection.execute("UPDATE invoice_creation_intents SET request_hash=?", ("f" * 64,))
    context = system(issuance)
    failed = await context.service.run()
    assert failed.attempt.code == Code.LOCAL_INTEGRITY
    assert failed.attempt.evidence is None
    assert await count(issuance, "payment_references") == 0
    assert (await context.work.get(TRANSACTION)).failure_streak == 1


async def test_foreign_account_job_cannot_be_claimed_or_read_by_a_processor(issuance, settings):
    credentials = settings.credentials().model_copy(update={"merchant_id": UUID(OTHER)})
    foreign = CallbackInbox(issuance.orders.database, credentials)
    await receive(foreign, merchant=OTHER, secret=SECRET)
    context = system(issuance)
    assert await context.service.run() is None
    assert await context.service.run(TRANSACTION) is None
    assert context.reader.calls == []
    assert await context.work.get(TRANSACTION) is None


async def test_common_order_read_exposes_provider_provenance_without_a_fake_human_actor(issuance):
    await issue(issuance)
    context = system(issuance)
    paid = await context.service.run()
    frame = await FinancialOrders(issuance.orders.database).get(
        issuance.order.id, issuance.orders.customer
    )
    assert frame.knowledge == PaymentKnowledge.MONEY_VERIFIED
    assert frame.receipt == paid.receipt
    assert frame.last_reconciliation == paid.attempt
    assert frame.last_recovery is None
    assert frame.held
