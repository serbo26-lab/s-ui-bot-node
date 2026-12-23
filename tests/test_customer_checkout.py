"""Exercise the bound purchase review, one provider send and payment resumption."""

from uuid import UUID

import pytest
from aiogram.types import User

from sui_bot.catalog.entries import CatalogEntries
from sui_bot.catalog.periods.values import PeriodField, PeriodValues
from sui_bot.integrations.platega.creation import CreatedInvoice
from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.orders.checkout.payment import PurchasePayments
from sui_bot.orders.checkout.service import PurchaseCheckout
from sui_bot.payments.issuance.repository import InvoiceIntents
from sui_bot.payments.issuance.service import InvoiceIssuer
from sui_bot.prototype.composition import compose
from sui_bot.telegram.catalog.checkout import CheckoutServices
from sui_bot.telegram.catalog.checkout_views import PAYMENT, REVIEW
from sui_bot.telegram.catalog.preview import SALE_CARD
from tests.native_panel_fixtures import native_settings as native_settings
from tests.test_catalog_visibility_browser import alert
from tests.test_catalog_visibility_browser import setup as setup
from tests.test_payment_evidence import MERCHANT, TRANSACTION
from tests.test_purchase_checkout import Admission, Pricing


class Creator:
    def __init__(self) -> None:
        self.calls = []
        self.failure = False

    async def create(self, request, *, content):
        self.calls.append((request, content))
        if self.failure:
            raise PlategaError("synthetic_timeout")
        return CreatedInvoice(
            transaction_id=UUID(TRANSACTION),
            checkout_url="https://pay.example.test/checkout",
            status="PENDING",
            expires_in_seconds=300,
        )


@pytest.fixture
async def customer_checkout(setup, request):
    app, server, panel = setup
    if number := getattr(request, "param", None):
        amount = PeriodValues().capture(PeriodField.QUOTA, number).quota_bytes
        async with app.database.transaction() as con:
            await con.execute("UPDATE catalog_periods SET quota_bytes=?", (amount,))
    await app.click("publish")
    await app.click("save")
    server.change(0, nodes=(1,))
    creation, wakes = Creator(), []
    services = CheckoutServices(
        PurchaseCheckout(
            app.database,
            panel,
            panel.settings.key,
            Pricing(),
            app.settings.is_allowed_test_actor,
            admission=Admission(),
        ),
        PurchasePayments(
            app.database,
            InvoiceIssuer(InvoiceIntents(app.database), creation),
            UUID(MERCHANT),
            "https://example.test/return",
            wakes.append,
        ),
    )
    app.dispatcher = compose(app.bot, app.database, app.settings, panel=panel, checkout=services)
    await app.text("/catalog")
    await app.click("offer_0")
    assert (await app.view()).state.route == SALE_CARD
    assert "refresh" not in (await app.view()).state.actions
    if number:
        assert f"{number} ГБ" in app.card_text(focused=True)
    await app.click("purchase_0")
    assert (await app.view()).state.route == REVIEW
    return app, services, creation, wakes, panel, server


async def test_bound_review_survives_restart_and_creates_exactly_one_invoice(customer_checkout):
    app, services, creation, wakes, panel, _ = customer_checkout
    review = await app.view()
    assert set(review.state.params) == {"request_key"}
    review_text = app.card_text(focused=True)
    assert "К оплате: 90 ₽" in review_text
    assert "Локации: 1" in review_text
    assert "Лимит IP: " in review_text
    assert "К сумме заказа может добавиться комиссия" in review_text
    assert "на странице оплаты" in review_text
    assert "platega" not in review_text.casefold()
    assert creation.calls == []
    assert await services.payments.active(1) is None
    confirm = app.button_data("confirm")
    await app.click("confirm", data=confirm, actor=User(id=2, is_bot=False, first_name="Example"))
    assert creation.calls == []

    app.dispatcher = compose(app.bot, app.database, app.settings, panel=panel, checkout=services)
    await app.click("confirm", data=confirm)
    payment = await app.view()
    assert payment.state.route == PAYMENT
    assert payment.message_id == review.message_id
    assert payment.parent_token == review.parent_token
    assert set(payment.state.params) == {"order_id"}
    assert f"Заказ #{payment.state.params['order_id']} — Покупка" in app.card_text(focused=True)
    assert creation.calls[0][0].amount_minor == 9000
    assert any(
        button.url == "https://pay.example.test/checkout"
        and button.text == "Оплатить"
        and button.style == "success"
        for row in app.session.markup.inline_keyboard
        for button in row
    )
    await app.click("confirm", data=confirm)
    await app.click("refresh")
    assert len(creation.calls) == 1
    assert wakes == [UUID(TRANSACTION)]
    await app.click("back")
    assert (await app.view()).state.route == SALE_CARD
    await app.text("/payment")
    assert (await app.view()).state.params["order_id"] == payment.state.params["order_id"]


async def test_changed_price_requires_review_and_does_not_send_an_invoice(customer_checkout):
    app, services, creation, _, _, _ = customer_checkout
    async with app.database.transaction() as connection:
        await connection.execute("UPDATE catalog_periods SET price_minor=price_minor+100")
    await app.click("confirm")
    assert "условия изменились" in alert(app)
    assert (await app.view()).state.route == REVIEW
    assert creation.calls == []
    assert await services.payments.active(1) is None


@pytest.mark.parametrize("staff", [False, True])
async def test_close_issued_invoice_releases_hold_and_removes_payment_card(
    customer_checkout, staff, monkeypatch
):
    from aiogram.exceptions import TelegramBadRequest

    from sui_bot.telegram.accounts.history import ABANDON, CUSTOMER_ABANDON, ENTRY, STAFF_ENTRY

    app, services, creation, _, _, _ = customer_checkout
    await app.click("confirm")
    old_message = app.session.card_id
    if staff:
        original = app.session.make_request

        async def reject_delete(bot, method, timeout=None):
            if method.__api_method__ == "deleteMessage" and method.message_id == old_message:
                raise TelegramBadRequest(method=method, message="Cannot delete this message")
            return await original(bot, method, timeout)

        monkeypatch.setattr(app.session, "make_request", reject_delete)
    issued = await services.payments.active(1)
    await app.text("/admin" if staff else "/profile")
    await app.click("payments")
    await app.click("order_0")
    await app.click("abandon")
    assert (await app.view()).state.route == (ABANDON if staff else CUSTOMER_ABANDON)
    assert "Новый счёт можно оформить сразу" in app.card_text(focused=True)
    await app.click("save")
    assert (await app.view()).state.route == (STAFF_ENTRY if staff else ENTRY)
    assert await services.payments.active(1) is None
    value = await services.payments.read(1, issued.order.id)
    assert value.dismissed
    assert not value.held
    assert value.closure is None
    assert value.reference == issued.reference
    assert len(creation.calls) == 1
    assert all(button.url is None for row in app.session.markup.inline_keyboard for button in row)
    expected = "editMessageReplyMarkup" if staff else "deleteMessage"
    assert any(
        call.__api_method__ == expected and call.message_id == old_message
        for call in app.session.calls
    )


async def test_unknown_provider_creation_never_reoffers_invoice_or_resends(customer_checkout):
    app, _, creation, wakes, _, _ = customer_checkout
    creation.failure = True
    await app.click("confirm")
    assert (await app.view()).state.route == PAYMENT
    assert "Создание счёта пока не подтверждено" in app.card_text(focused=True)
    assert set((await app.view()).state.actions) == {"refresh"}
    await app.click("refresh")
    await app.text("/payment")
    assert len(creation.calls) == 1
    assert wakes == []


@pytest.mark.parametrize(
    "field,bad",
    [
        ("agent_protocol", 1),
        ("assignment_mode", ""),
        ("template_target_version", 0),
        ("enable", False),
    ],
)
async def test_member_without_native_assignment_readiness_blocks_confirm(
    customer_checkout, field, bad
):
    app, services, creation, _, _, server = customer_checkout
    server.nodes[0][field] = bad
    await app.click("confirm")
    assert not creation.calls
    assert await services.payments.active(1) is None


async def test_unready_sale_card_suppresses_purchase_and_recovers_on_refresh(customer_checkout):
    app, _, creation, _, _, server = customer_checkout
    server.change(0, nodes=())
    await app.click("back")
    assert (await app.view()).state.route == SALE_CARD
    assert "Локации: 0" in app.card_text(focused=True)
    assert "Покупка пока недоступна" in app.card_text(focused=True)
    assert "purchase_0" not in (await app.view()).state.actions

    server.detail_failure = True
    await app.click("refresh")
    assert "Локации: нет данных" in app.card_text(focused=True)
    assert "purchase_0" not in (await app.view()).state.actions
    server.detail_failure = False
    server.change(0, nodes=(1,))
    server.nodes[0]["enable"] = False
    await app.click("refresh")
    assert "purchase_0" not in (await app.view()).state.actions
    server.nodes[0]["enable"] = True
    await app.click("refresh")
    assert "purchase_0" in (await app.view()).state.actions
    assert "refresh" not in (await app.view()).state.actions
    assert creation.calls == []


@pytest.mark.parametrize("customer_checkout", ["1,004"], indirect=True)
async def test_fractional_limit_survives_catalog_review_and_invoice(customer_checkout):
    app, _, creation, _, _, _ = customer_checkout
    before = await CatalogEntries(app.database).get("example")
    assert "1,004 ГБ" in app.card_text(focused=True)
    assert "К оплате: 90 ₽" in app.card_text(focused=True)
    await app.click("confirm")
    assert creation.calls[0][0].amount_minor == 9000
    assert (await CatalogEntries(app.database).get("example")).periods == before.periods
