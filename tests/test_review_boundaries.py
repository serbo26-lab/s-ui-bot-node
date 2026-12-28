"""Regression cases for refunds before and during native service in the integrated candidate."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import aiosqlite
import pytest

from sui_bot.catalog.binding.transfers import protected
from sui_bot.local_access import Selection
from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.application.worker import PaidPurchaseWorker
from sui_bot.orders.checkout.payment import PurchasePayments
from sui_bot.orders.models import ActiveOrderConflict
from sui_bot.payments.inbox.repository import CallbackInbox
from sui_bot.payments.issuance.repository import InvoiceIntents
from sui_bot.payments.issuance.service import InvoiceIssuer
from sui_bot.payments.reading.history import History, Mode
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from sui_bot.telegram.accounts.history import retryable
from sui_bot.telegram.catalog.checkout_views import status_key
from tests.callback_fixtures import encoded_callback, receive
from tests.native_panel_fixtures import detail
from tests.reconciliation_fixtures import system
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_access_lifecycle import selection
from tests.test_catalog_publication import catalog as catalog
from tests.test_customer_checkout import Creator
from tests.test_native_paid_application import fund, order_for, service_for
from tests.test_payment_evidence import MERCHANT, TRANSACTION, Reader, observation
from tests.test_platega_client import settings as settings
from tests.test_purchase_checkout import checkout as checkout
from tests.test_service_corrections import refund
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


class FreshInvoice(Creator):
    async def create(self, request, *, content):
        invoice = await super().create(request, content=content)
        return invoice.model_copy(update={"transaction_id": uuid4()})


async def issue(checkout, order, creator=None, *, actor=100):
    db = checkout.database
    creator = creator or FreshInvoice()

    def clock():
        return checkout.clock.now

    payments = PurchasePayments(
        db,
        InvoiceIssuer(InvoiceIntents(db), creator, clock=clock),
        UUID(MERCHANT),
        "https://example.test/return",
        lambda txn: None,
        clock=clock,
    )
    saved = await payments.issue(actor, order.id, "Synthetic")
    assert len(creator.calls) == 1
    assert saved.reference is not None
    return saved


async def test_refund_before_claim_releases_exact_hold_and_allows_next_invoice(checkout, settings):
    db = checkout.database
    order = await order_for(checkout)
    await fund(checkout, order)
    await refund(db, order, checkout.clock.now)
    restarted = Database(db.path)
    history = FinancialOrders(restarted)
    assert await history.active(order.customer_ref) is None
    saved = await history.get(order.id, order.customer_ref)
    assert saved.receipt
    assert saved.obligation
    assert saved.application is None
    assert saved.adjustment.state == "full"
    assert status_key(saved, None) == "refunded_before_service"
    assert not retryable(saved)
    directory = History(restarted, lambda actor: actor == 200)
    assert not (await directory.page(200, staff=True, mode=Mode.PROBLEMS)).records
    assert (await directory.page(200, staff=True, mode=Mode.REFUNDS)).records[0].value == saved
    panel, app = service_for(checkout)
    await PaidPurchaseWorker(app).apply_pending()
    with pytest.raises(ApplicationUnavailable):
        await app.run(order.id, order.customer_ref)
    assert not panel.writes
    replacement = await order_for(checkout)
    await issue(checkout, replacement)
    inbox = CallbackInbox(restarted, settings.credentials())
    event = encoded_callback(status="CHARGEBACKED", payload="order:" + order.id)
    for _ in range(2):
        await receive(inbox, content=event, now=checkout.clock.now + timedelta(days=1, hours=1))
    await refund(db, order, checkout.clock.now + timedelta(days=1))
    async with restarted.transaction() as conn:
        async with conn.execute("SELECT COUNT(*) FROM refunded_before_service") as cur:
            assert (await cur.fetchone())[0] == 1
        with pytest.raises(aiosqlite.IntegrityError):
            await conn.execute("DELETE FROM refunded_before_service")
    assert (await history.active(order.customer_ref)).order == replacement


@pytest.mark.parametrize("claimed", [True, False])
async def test_refund_serializes_against_native_claim_and_unknown_send(checkout, claimed):
    db = checkout.database
    order = await order_for(checkout)
    await fund(checkout, order)
    panel, app = service_for(checkout)
    ready, finish = asyncio.Event(), asyncio.Event()
    calls = []

    async def pause_before_claim():
        ready.set()
        await finish.wait()
        return ()

    async def lost(target):
        calls.append(target)
        ready.set()
        await finish.wait()
        raise asyncio.CancelledError()

    panel.create_client = lost
    if not claimed:
        panel.clients = pause_before_claim
    task = asyncio.create_task(app.run(order.id, order.customer_ref))
    try:
        await asyncio.wait_for(ready.wait(), 10)
        await refund(db, order, checkout.clock.now)
    finally:
        finish.set()
        outcome = (await asyncio.gather(task, return_exceptions=True))[0]
    saved = await FinancialOrders(db).get(order.id, order.customer_ref)
    assert saved.held == claimed
    assert saved.refunded_before_service != claimed
    assert len(calls) == int(claimed)
    if not claimed:
        assert isinstance(outcome, ApplicationUnavailable)
        return
    assert isinstance(outcome, asyncio.CancelledError)
    assert retryable(saved)
    await PaidPurchaseWorker(app).apply_pending()
    pending = await app.run(order.id, order.customer_ref)
    assert pending.phase == "needs_review"
    with pytest.raises(ActiveOrderConflict):
        await order_for(checkout)
    panel.cards = [detail(id=20, **pending.target.wire())]
    assert (await app.run(order.id, order.customer_ref)).phase == "applied"
    assert len(calls) == 1
    assert not (await FinancialOrders(db).get(order.id, order.customer_ref)).refunded_before_service


@pytest.mark.parametrize(
    ("status", "amount"), [("DISPUTED", "90"), ("PARTIALLY_REFUNDED", "10"), ("CHARGEBACKED", None)]
)
async def test_nonfinal_adjustments_keep_the_hold(checkout, status, amount):
    db = checkout.database
    order = await order_for(checkout)
    await fund(checkout, order)
    financial = FinancialOrders(db)
    saved = await financial.get(order.id, order.customer_ref)
    value = observation(saved, status=status, refunded_amount=amount)
    context = system(SimpleNamespace(orders=SimpleNamespace(database=db)), reader=Reader(value))
    assert (await context.service.run()).receipt
    current = await financial.active(order.customer_ref)
    assert current.order == order
    assert current.adjustment.state in {"partial", "review", "disputed"}
    assert not current.refunded_before_service
    with pytest.raises(ActiveOrderConflict):
        await order_for(checkout)


async def test_upgrade_v60_backfills_unsent_full_refund_without_provider(tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:60])
        # v60 issued node-only orders before listener settings existed.
        patch.setattr("sui_bot.local_access.resolve", AsyncMock(return_value=None))
        patch.setattr("sui_bot.warp_access.read", AsyncMock(return_value=Selection(0, {})))
        previous = await catalog.__wrapped__(tmp_path)
        env = await checkout.__wrapped__(previous)
        order = await order_for(env)
        await fund(env, order)
        # Only the fixture writer runs modern code against a v60 database.
        # Expose its historical reads to the current reconciliation query
        # while creating the refund. Migrate the original v60 schema.
        async with env.database.transaction() as conn:
            await conn.execute(
                """CREATE VIEW settlement_evidence AS
                   SELECT order_id,state,cumulative,observed_at,id AS sequence
                   FROM payment_adjustments"""
            )
        await refund(env.database, order, env.clock.now)
        async with env.database.transaction() as conn:
            await conn.execute("DROP VIEW settlement_evidence")
            async with conn.execute("SELECT MAX(version) FROM schema_migrations") as cur:
                assert (await cur.fetchone())[0] == 60
        assert await env.ledger.active(order.customer_ref) == order
    for _ in range(2):
        await migrations.migrate(env.database)
    saved = await FinancialOrders(env.database).get(order.id, order.customer_ref)
    assert saved.refunded_before_service
    assert not saved.held
    assert saved.receipt
    assert saved.obligation
    async with (
        env.database.connect() as conn,
        conn.execute("SELECT state FROM settlement_evidence WHERE order_id=?", (order.id,)) as cur,
    ):
        assert [row[0] for row in await cur.fetchall()] == ["full"]
    await issue(env, await order_for(env))


@pytest.mark.parametrize("kind", ["renew", "change"])
async def test_refunded_existing_access_no_longer_blocks_target(issuance, kind):
    db, panel = issuance.database, issuance.panel
    service, view, key, _ = await selection(issuance, kind, price=13000)
    order = await service.confirm(view, key, NOW)
    await fund(issuance, order)
    await refund(db, order, NOW)
    worker = AccessWorker(db, panel, "primary", lambda: NOW)
    await worker.scan()
    assert not panel.writes
    with pytest.raises(ApplicationUnavailable):
        await worker.apply(order.id)
    async with db.connect() as conn:
        assert not await protected(conn, order.snapshot.target.client_id)
    assert await FinancialOrders(db).active(order.customer_ref) is None


async def test_late_payment_refund_leaves_an_unrelated_newer_hold_intact(checkout):
    db, now = checkout.database, checkout.clock.now
    old = await order_for(checkout)
    ref = await PaymentEvidenceLedger(db).register(
        old.id, old.customer_ref, TRANSACTION, MERCHANT, now=now
    )
    canceled = observation(SimpleNamespace(reference=ref), status="CANCELED")
    context = system(SimpleNamespace(orders=SimpleNamespace(database=db)), reader=Reader(canceled))
    await context.service.run(TRANSACTION)
    checkout.clock.now += timedelta(seconds=30)
    new = await order_for(checkout)
    await fund(checkout, old)
    await refund(db, old, now)
    assert (await FinancialOrders(db).active(old.customer_ref)).order == new
    await issue(checkout, new)
    original = await FinancialOrders(db).get(old.id, old.customer_ref)
    assert original.closure
    assert original.refunded_before_service
    async with db.transaction() as conn:
        with pytest.raises(aiosqlite.IntegrityError, match="Unresolved rights"):
            await conn.execute(
                "INSERT INTO commercial_order_holds VALUES(?,?)", (old.customer_ref, old.id)
            )
