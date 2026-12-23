"""Reconcile synthetic, independently read provider totals against real issued orders."""

import json
from datetime import timedelta

import pytest

from sui_bot.integrations.platega.wire import decode_transaction
from sui_bot.orders.application.manual import eligible
from sui_bot.orders.application.worker import PaidPurchaseWorker
from sui_bot.payments.reading.history import History, Mode
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.payments.reconciliation.models import Code
from sui_bot.payments.reconciliation.repository import ReconciliationWork
from sui_bot.payments.reconciliation.service import ProviderReconciler
from sui_bot.payments.recovery.service import PaymentRecovery
from sui_bot.storage.database import Database
from sui_bot.telegram.accounts.history import customer_can_close, retryable
from sui_bot.telegram.catalog.checkout_views import payment_url, status_key
from tests.test_catalog_publication import catalog as catalog
from tests.test_native_paid_application import order_for, service_for
from tests.test_payment_evidence import MERCHANT, Reader
from tests.test_purchase_checkout import checkout as checkout
from tests.test_review_boundaries import issue


def response(invoice, status, **changes):
    expected = invoice.reference.expected
    wire = {
        "id": str(expected.transaction_id),
        "merchantId": MERCHANT,
        "payload": expected.payload,
        "status": status,
        "paymentDetails": {"currency": "RUB", "amount": expected.amount_minor // 100},
    }
    return Reader(decode_transaction(json.dumps(wire | changes).encode()))


async def reconcile(context, invoice, status="CONFIRMED", **changes):
    reader = response(invoice, status, **changes)
    work = ReconciliationWork(Database(context.database.path), MERCHANT)
    transaction = invoice.reference.expected.transaction_id
    service = ProviderReconciler(work, reader, clock=lambda: context.clock.now)
    result = await service.run(transaction)
    assert reader.calls == [transaction]
    return result


async def state(context, invoice):
    records = FinancialOrders(Database(context.database.path))
    return await records.get(invoice.order.id, invoice.order.customer_ref)


@pytest.mark.parametrize(
    "status,changes",
    [
        *[
            (
                "CONFIRMED",
                {
                    "paymentDetails": {"currency": "RUB", "amount": total},
                    "paidAmount": total,
                    "pendingAmount": 0,
                    "refundedAmount": 0,
                    "comission": fee,
                    "comissionType": 0,
                },
            )
            for total, fee in [(89, 0), (101, 0), (102, 11)]
        ],
        ("CONFIRMED", {"paidAmount": 0, "pendingAmount": 90}),
        ("CONFIRMED", {"paidAmount": 1}),
        ("CONFIRMED", {"paidAmount": 90, "pendingAmount": 1}),
        ("CONFIRMED", {"refundedAmount": 90}),
        ("CONFIRMED", {"comission": 5, "comissionType": 0}),
        (
            "CONFIRMED",
            {
                "comission": 5,
                "comissionType": 0,
                "paymentDetails": {"amount": 95, "currency": "RUB"},
                "paidAmount": 0,
                "pendingAmount": 95,
            },
        ),
        ("CANCELED", {"paidAmount": 90}),
        ("CANCELED", {"refundedAmount": 2}),
    ],
)
async def test_conflicting_totals_cannot_pay_or_close(checkout, status, changes):
    invoice = await issue(checkout, await order_for(checkout))
    rejected = await reconcile(checkout, invoice, status, **changes)
    assert rejected.attempt.code == Code.AMOUNT
    panel, service = service_for(checkout)
    await PaidPurchaseWorker(service).apply_pending()
    current = await state(checkout, invoice)
    assert not panel.writes
    assert current.held
    assert not current.receipt
    assert not current.closure
    assert payment_url(current, checkout.clock.now) is None
    checkout.clock.now += timedelta(hours=1)
    result = await reconcile(checkout, invoice, paidAmount=90, pendingAmount=0, refundedAmount=0)
    assert result.receipt
    await PaidPurchaseWorker(service).apply_pending()
    assert len(panel.writes) == 1


@pytest.mark.parametrize("admin", [False, True])
@pytest.mark.parametrize("status", ["CHARGEBACKED", "DISPUTED", "PARTIALLY_REFUNDED"])
async def test_unsettled_adjustment_survives_cancellation_and_late_receipt(checkout, admin, status):
    invoice = await issue(checkout, await order_for(checkout))
    fields = {"refundedAmount": 90} if status == "CHARGEBACKED" else {}
    if admin:
        await PaymentRecovery(checkout.database, lambda actor: actor == 200).recover(
            200,
            invoice.order.id,
            invoice.order.customer_ref,
            invoice.reference.expected.transaction_id,
            response(invoice, status, **fields),
            now=checkout.clock.now,
        )
    else:
        await reconcile(checkout, invoice, status, **fields)
    checkout.clock.now += timedelta(hours=1)
    await reconcile(checkout, invoice, "CANCELED")
    current = await state(checkout, invoice)
    assert current.held
    assert not current.closure
    assert not eligible(current)
    assert not customer_can_close(current)
    history = History(checkout.database, lambda actor: actor == 200)
    assert (await history.page(200, staff=True, mode=Mode.PROBLEMS)).count == 1
    assert (await history.page(200, staff=True, mode=Mode.PROBLEMS, owner=101)).count == 0
    assert (await history.page(200, staff=True, mode=Mode.AWAITING)).count == 0
    checkout.clock.now += timedelta(hours=1)
    paid = await reconcile(checkout, invoice)
    assert paid.receipt
    panel, service = service_for(checkout)
    await PaidPurchaseWorker(service).apply_pending()
    current = await state(checkout, invoice)
    assert current.held
    assert current.obligation
    assert current.settlement_review
    assert not current.application
    assert not retryable(current)
    assert status_key(current, None) == "review"
    assert not panel.writes
    checkout.clock.now += timedelta(hours=6)
    await reconcile(checkout, invoice, "CHARGEBACKED", refundedAmount=90)
    settled = await state(checkout, invoice)
    assert not settled.held
    assert settled.refunded_before_service
    assert settled.receipt == paid.receipt
    assert not settled.settlement_review
    assert not settled.application


@pytest.mark.parametrize("status", ["DISPUTED", "PARTIALLY_REFUNDED", "CHARGEBACKED"])
async def test_adjustment_during_native_preflight_rechecks_funding_at_claim(checkout, status):
    invoice = await issue(checkout, await order_for(checkout))
    await reconcile(checkout, invoice)
    panel, service = service_for(checkout)

    async def before_claim():
        checkout.clock.now += timedelta(hours=6)
        await reconcile(checkout, invoice, status)
        return ()

    panel.clients = before_claim
    await PaidPurchaseWorker(service).apply_pending()
    current = await state(checkout, invoice)
    assert current.held
    assert current.receipt
    assert not current.application
    assert current.settlement_review
    assert not panel.writes


@pytest.mark.parametrize("prior", ["DISPUTED", "CHARGEBACKED", "PARTIALLY_REFUNDED", "both", None])
async def test_partial_amount_can_clarify_only_an_earlier_partial(checkout, prior):
    invoice = await issue(checkout, await order_for(checkout))
    if prior == "both":
        # Identical review amount and state must not hide a distinct GET.
        await reconcile(checkout, invoice, "PARTIALLY_REFUNDED")
        checkout.clock.now += timedelta(hours=1)
        prior = "CHARGEBACKED"
    if prior:
        await reconcile(checkout, invoice, prior)
        checkout.clock.now += timedelta(hours=1)
    await reconcile(checkout, invoice)
    checkout.clock.now += timedelta(hours=6)
    await reconcile(checkout, invoice, "PARTIALLY_REFUNDED", refundedAmount=2)
    panel, service = service_for(checkout)
    await PaidPurchaseWorker(service).apply_pending()
    current = await state(checkout, invoice)
    assert current.adjustment.cumulative == 200
    assert current.settlement_review == (prior in {"DISPUTED", "CHARGEBACKED"})
    assert len(panel.writes) == int(not current.settlement_review)


async def test_referrals_count_a_second_valid_order_once_and_reverse_during_pause(checkout):
    from sui_bot.referrals.service import Mode as ReferralMode
    from sui_bot.referrals.service import Referrals
    from tests.test_commercial_runtime import register, runtime

    panel, service, _ = runtime(checkout)
    inviter = await register(checkout, 200)
    refs = Referrals(checkout.database)
    assert await refs.accept(100, "ref_200", checkout.clock.now)

    async def discount():
        restarted = Referrals(Database(checkout.database.path))
        return (await restarted.charge(inviter.reference, 10000)).discount_minor

    invoices = []
    for _ in range(2):
        invoice = await issue(checkout, await order_for(checkout))
        invoices.append(invoice)
        await reconcile(checkout, invoice)
        await PaidPurchaseWorker(service).apply_pending()
        assert await discount() == 500
    assert len(panel.writes) == 2

    await refs.switch(300, 1, ReferralMode.EARNED, checkout.clock.now)
    checkout.clock.now += timedelta(hours=6)
    await reconcile(checkout, invoices[0], "CHARGEBACKED", refundedAmount=100)
    assert await discount() == 500
    await reconcile(checkout, invoices[1], "PARTIALLY_REFUNDED", refundedAmount=20)
    assert await discount() == 500
    for _ in range(2):
        checkout.clock.now += timedelta(hours=1)
        await reconcile(checkout, invoices[1], "CHARGEBACKED", refundedAmount=100)
        assert await discount() == 0
    async with (
        checkout.database.connect() as conn,
        conn.execute("SELECT count(*),sum(delta) FROM payment_adjustments") as cur,
    ):
        assert tuple(await cur.fetchone()) == (3, 20000)


async def test_restriction_after_issue_preserves_receipt_and_one_delivery(checkout):
    from sui_bot.restrictions.admission import CustomerBlocked
    from tests.test_restriction_admission import restrict

    invoice = await issue(checkout, await order_for(checkout))
    await restrict(checkout.database)
    assert (await reconcile(checkout, invoice)).receipt
    panel, service = service_for(checkout)
    for _ in range(2):
        await PaidPurchaseWorker(service).apply_pending()
    assert len(panel.writes) == 1
    assert (await state(checkout, invoice)).application.phase == "applied"
    with pytest.raises(CustomerBlocked):
        await order_for(checkout)


@pytest.mark.parametrize("admin", [False, True])
async def test_dispute_after_service_remains_visible_without_repeating_access(checkout, admin):
    invoice = await issue(checkout, await order_for(checkout))
    assert (await reconcile(checkout, invoice)).receipt
    panel, service = service_for(checkout)
    await PaidPurchaseWorker(service).apply_pending()
    checkout.clock.now += timedelta(hours=6)
    if admin:
        await PaymentRecovery(checkout.database, lambda actor: actor == 200).recover(
            200,
            invoice.order.id,
            invoice.order.customer_ref,
            invoice.reference.expected.transaction_id,
            response(invoice, "DISPUTED"),
            now=checkout.clock.now,
        )
    else:
        await reconcile(checkout, invoice, "DISPUTED")
    history = History(checkout.database, lambda actor: actor == 200)
    for mode in (Mode.PROBLEMS, Mode.APPLIED):
        page = await history.page(200, staff=True, mode=mode)
        assert page.count == 1
        current = page.records[0].value
        assert current.application.phase == "applied"
        assert current.settlement_review
        assert status_key(current, None) == "applied_review"
        assert not retryable(current)
        assert not current.held
        assert (await history.page(200, staff=True, mode=mode, owner=101)).count == 0
    await PaidPurchaseWorker(service).apply_pending()
    assert len(panel.writes) == 1
    checkout.clock.now += timedelta(hours=6)
    await reconcile(checkout, invoice, "CHARGEBACKED", refundedAmount=90)
    assert (await history.page(200, staff=True, mode=Mode.PROBLEMS)).count == 0
    assert status_key(await state(checkout, invoice), None) == "refunded"


@pytest.mark.parametrize("disputed", [False, True])
async def test_repeated_partial_clarification_is_not_another_refund(checkout, disputed):
    invoice = await issue(checkout, await order_for(checkout))
    paid = await reconcile(checkout, invoice)
    if disputed:
        checkout.clock.now += timedelta(hours=6)
        await reconcile(checkout, invoice, "DISPUTED")
    history = History(checkout.database, lambda actor: actor == 200)
    panel, service = service_for(checkout)
    worker = PaidPurchaseWorker(service)
    for total in (2, None, 2, 2, None, 1, 2):
        checkout.clock.now += timedelta(hours=6)
        fields = {"refundedAmount": total} if total is not None else {}
        await reconcile(checkout, invoice, "PARTIALLY_REFUNDED", **fields)
        current = await state(checkout, invoice)
        assert current.receipt == paid.receipt
        assert current.adjustment.cumulative == 200
        assert current.adjustment.state == ("partial" if total == 2 else "review")
        assert current.settlement_review == (disputed or total != 2)
        # A paid but unserved order also belongs in Problems.
        assert (await history.page(200, staff=True, mode=Mode.PROBLEMS)).count == 1
        if current.settlement_review:
            await worker.apply_pending()
            assert not panel.writes
    async with checkout.database.connect() as conn:
        async with conn.execute("SELECT SUM(delta) FROM payment_adjustments") as cur:
            assert (await cur.fetchone())[0] == 200
        async with conn.execute("SELECT count(*) FROM refund_rechecks") as cur:
            assert (await cur.fetchone())[0] == 3
    await worker.apply_pending()
    await worker.apply_pending()
    assert len(panel.writes) == int(not disputed)
    assert (await history.page(200, staff=True, mode=Mode.PROBLEMS)).count == int(disputed)


async def test_repeated_staff_evidence_requires_a_later_verified_read(checkout):
    invoice = await issue(checkout, await order_for(checkout))
    await reconcile(checkout, invoice)
    recovery = PaymentRecovery(checkout.database, lambda actor: actor == 200)
    history = History(checkout.database, lambda actor: actor == 200)
    panel, service = service_for(checkout)
    checkout.clock.now += timedelta(hours=6)
    await reconcile(checkout, invoice, "PARTIALLY_REFUNDED", refundedAmount=2)
    for _ in range(2):
        checkout.clock.now += timedelta(hours=6)
        result = await recovery.recover(
            200,
            invoice.order.id,
            invoice.order.customer_ref,
            invoice.reference.expected.transaction_id,
            response(invoice, "PARTIALLY_REFUNDED"),
            now=checkout.clock.now,
        )
        card = await state(checkout, invoice)
        assert card.settlement_review
        assert card.last_recovery == result.observation
        assert card.last_recovery.observed_at == checkout.clock.now
        await PaidPurchaseWorker(service).apply_pending()
        assert not panel.writes
        checkout.clock.now += timedelta(hours=6)
        await reconcile(checkout, invoice, "PARTIALLY_REFUNDED", refundedAmount=2)
        assert not (await state(checkout, invoice)).settlement_review
    await PaidPurchaseWorker(service).apply_pending()
    assert len(panel.writes) == 1
    assert (await history.page(200, staff=True, mode=Mode.PROBLEMS)).count == 0


async def test_same_time_rechecks_preserve_both_staff_actors(checkout):
    invoice = await issue(checkout, await order_for(checkout))
    await reconcile(checkout, invoice)
    recovery = PaymentRecovery(checkout.database, lambda actor: actor in (200, 201))
    checkout.clock.now += timedelta(hours=6)
    for actor in (200, 200, 201, 201):
        result = await recovery.recover(
            actor,
            invoice.order.id,
            invoice.order.customer_ref,
            invoice.reference.expected.transaction_id,
            response(invoice, "PARTIALLY_REFUNDED"),
            now=checkout.clock.now,
        )
        assert result.observation.actor_id == actor
        assert (await state(checkout, invoice)).last_recovery == result.observation
    async with (
        checkout.database.connect() as conn,
        conn.execute("SELECT actor_id FROM recovery_history ORDER BY recheck") as cur,
    ):
        assert [r[0] for r in await cur.fetchall()] == [200, 201]
