"""Synthetic, offline regressions for payment support and delayed panel reads."""

from datetime import timedelta
from decimal import Decimal

import pytest
from aiogram.types import User

from sui_bot.content.defaults import stock
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.application.service import PaidPurchase
from sui_bot.orders.application.worker import PaidPurchaseWorker
from sui_bot.payments.problems import statuses
from sui_bot.payments.reading.history import History, Mode
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.storage.database import Database
from sui_bot.telegram.catalog.checkout_views import status_key
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.payment_notices import PaymentNotices
from tests import invoice_fixtures
from tests.invoice_fixtures import issue
from tests.reconciliation_fixtures import system
from tests.recovery_fixtures import observation
from tests.support.telegram_app import Harness
from tests.test_catalog_drafts import NOW
from tests.test_catalog_publication import catalog as catalog
from tests.test_existing_edit_receipts import paid
from tests.test_native_paid_application import fund, order_for, service_for
from tests.test_orders import orders as orders
from tests.test_payment_evidence import Reader
from tests.test_purchase_checkout import checkout as checkout
from tests.trial_fixtures import issuance as issuance


def messages(admin):
    return [m for m in admin.session.calls if m.__api_method__ == "sendMessage"]


async def test_delayed_purchase_recovery_after_restart_without_second_create(checkout, admin):
    db = checkout.database
    panel, service = service_for(checkout)
    order = await order_for(checkout)
    await fund(checkout, order)

    async def lost_read():
        panel.failure = PanelError("transport_error")

    panel.after_write = lost_read
    await PaidPurchaseWorker(service).apply_pending()
    saved = await FinancialOrders(db).get(order.id, order.customer_ref)
    assert saved.application.phase == "needs_review"
    content = ContentRepository(db)
    await content.seed(stock())

    async def deliver(seconds):
        await PaymentNotices(
            admin.bot,
            Database(db.path),
            SqlCopy(content),
            (1, 2),
            clock=lambda: NOW + timedelta(seconds=seconds),
        ).deliver()

    await deliver(299)
    assert not messages(admin)
    await deliver(300)
    await deliver(301)
    assert [m.chat_id for m in messages(admin)] == [1, 2]
    assert order.id[:8] in messages(admin)[0].text
    await deliver(300 + 6 * 3600)
    assert len(messages(admin)) == 4
    panel.failure = None
    for _ in range(2):
        worker = PaidPurchaseWorker(PaidPurchase(Database(db.path), panel, "panel-one"))
        await worker.apply_pending()
        await deliver(301 + 6 * 3600)
    saved = await FinancialOrders(db).get(order.id, order.customer_ref)
    assert saved.application.phase == "applied"
    assert not saved.held
    assert len(panel.writes) == 1
    assert len(messages(admin)) == 6
    assert "выдача доступа подтверждены" in messages(admin)[-1].text


@pytest.mark.parametrize("kind", ["renew", "change"])
async def test_delayed_edit_visibility_proves_original_command_once(issuance, kind):
    db, panel = issuance.database, issuance.panel
    order = await paid(issuance, kind)
    write = panel.edit_access
    original = panel.cards
    visible = []

    async def delayed(edit):
        await write(edit)
        visible.extend(panel.cards)
        panel.cards = original

    panel.edit_access = delayed
    worker = AccessWorker(db, panel, "primary", lambda: issuance.clock.now)
    await worker.scan()
    await worker.scan()
    saved = await FinancialOrders(db).get(order.id, order.customer_ref)
    assert saved.application.phase == "needs_review"
    panel.cards = visible
    for _ in range(2):
        await AccessWorker(Database(db.path), panel, "primary", lambda: issuance.clock.now).scan()
    saved = await FinancialOrders(db).get(order.id, order.customer_ref)
    assert saved.application.phase == "applied"
    assert len(panel.writes) == 1


async def test_rejected_edit_alert_opens_only_the_correct_private_staff_card(issuance, admin):
    db, panel = issuance.database, issuance.panel
    order = await paid(issuance, "renew")

    async def rejected(edit):
        panel.writes.append(edit)
        raise PanelError("client_identity_conflict", status=412)

    panel.edit_access = rejected
    content = ContentRepository(db)
    await content.seed(stock())
    app = Harness(admin.bot, db, admin.settings, admin.session)
    for _ in range(2):
        await AccessWorker(db, panel, "primary", lambda: issuance.clock.now).scan()
        await PaymentNotices(
            admin.bot, db, SqlCopy(content), (1,), clock=lambda: issuance.clock.now
        ).deliver()
    assert len(panel.writes) == len(messages(admin)) == 1
    notice = messages(admin)[0]
    assert "отклонила" in notice.text
    data = notice.reply_markup.inline_keyboard[0][0].callback_data
    message_id = admin.session.counter
    outsider = User(id=999, is_bot=False, first_name="Example")
    await app.click("", actor=outsider, data=data, message_id=message_id)
    await app.click("", data=data, message_id=message_id + 1)
    assert admin.session.markup is None
    await app.click("", data=data, message_id=message_id)
    assert order.id in app.card_text()
    assert app.button_data("details")
    await app.click("back")
    assert app.button_data("payments")


invoice_setup = invoice_fixtures.issuance


async def test_mismatch_visible_before_receipt_then_cleared_by_verified_read(invoice_setup):
    invoice = invoice_setup
    await issue(invoice)
    db = invoice.orders.database
    history = History(db, lambda actor: actor == 1)
    assert not await statuses(db, NOW + timedelta(hours=6))
    ctx = system(invoice, reader=Reader(observation(invoice, amount=Decimal("89.99"))))
    await ctx.service.run()
    issues = await statuses(db, NOW)
    assert [v.reason for v in issues.values()] == ["verification"]
    records = (await history.page(1, staff=True, mode=Mode.PROBLEMS)).records
    assert [r.value.order.id for r in records] == list(issues)
    assert records[0].value.receipt is None
    assert records[0].value.verification_conflict
    assert status_key(records[0].value, None) == "review"
    assert not (await history.page(1, staff=True, mode=Mode.AWAITING)).records
    retry = system(invoice)
    retry.times[0] += timedelta(minutes=1)
    assert (await retry.service.run()).receipt
    assert not await statuses(db, retry.times[0])
    assert not (await history.page(1, staff=True)).records[0].value.verification_conflict
