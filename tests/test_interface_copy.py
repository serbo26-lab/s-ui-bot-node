"""SQL presentation of long names, non-BMP text and scoped subscription choices."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest

from sui_bot.content.defaults import stock
from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.rendering import VARIABLE, render
from sui_bot.content.repository import ContentRepository
from sui_bot.content.splitting import split
from sui_bot.orders.application.worker import PaidPurchaseWorker
from sui_bot.payments.reading.history import History, Mode
from sui_bot.payments.recovery.service import PaymentRecovery
from sui_bot.prototype.checkout import checkout_services
from sui_bot.prototype.composition import compose
from sui_bot.telegram.accounts.history import PaymentViews
from sui_bot.telegram.catalog.checkout_views import CheckoutViews
from sui_bot.telegram.content import document_text
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.subscriptions.commerce import OPTIONS, VERIFY
from tests.native_panel_fixtures import detail
from tests.support.telegram_app import create_harness
from tests.test_catalog_publication import catalog as catalog
from tests.test_customer_checkout import Creator
from tests.test_native_paid_application import order_for, service_for
from tests.test_payment_evidence import MERCHANT
from tests.test_purchase_checkout import checkout as checkout
from tests.test_purchase_checkout import proposal, trial
from tests.test_review_boundaries import issue
from tests.test_settlement import reconcile, response
from tests.trial_fixtures import Panel, offer


def test_stock_copy_keeps_whole_variables_and_native_utf16_entities():
    label = "🌱 Иван & <Аня> 🚀"
    link = Entity("text_link", 0, utf16_length(label), {"url": "https://example.test/help"})
    field = RichText(label, (link,))
    title = RichText("🧭 Пример")
    for key, source in stock().items():
        fields = VARIABLE.findall(source.text)
        if not fields:
            continue
        result = document_text(title, render(source, dict.fromkeys(fields, field)))
        wire = result.text.encode("utf-16-le")
        links = [
            e for e in result.entities if e.type == "text_link" and e.attributes == link.attributes
        ]
        assert len(links) == len(fields), key
        for item in links:
            chunk = wire[item.offset * 2 : (item.offset + item.length) * 2]
            assert chunk.decode("utf-16-le") == label, key


def test_long_welcome_survives_native_message_boundaries():
    name = "🌳 Новый пользователь  " * 480
    content = render(stock()["welcome"], {"bot_name": name})
    chunks = split(content)
    assert len(chunks) > 1
    assert all(utf16_length(chunk.text) <= 4096 for chunk in chunks)
    assert "".join(chunk.text for chunk in chunks) == content.text
    assert sum(e.length for part in chunks for e in part.entities) == content.entities[0].length


@pytest.mark.parametrize("volume,used", [(1000, 12), (500, 500), (1000, 1000)])
async def test_remaining_time_and_renewal_are_distinct_after_catalog_shrinks(
    tmp_path, volume, used
):
    panel = Panel()
    expiry = int(datetime.now(UTC).timestamp()) + 86400
    panel.cards = [
        detail(
            desc="TGID=1 PLAN=example",
            expiry=expiry,
            nextReset=expiry,
            volume=volume,
            up=used,
            down=0,
            remark="",
            inbounds=[],
        )
    ]
    app = await create_harness(tmp_path, panel=panel)
    try:
        for i, key in enumerate(["example", *(f"item{n}" for n in range(7))]):
            await offer(app.database, key, position=i)
        creator = Creator()
        creator.merchant_id = UUID(MERCHANT)
        payments = SimpleNamespace(client=creator, worker=SimpleNamespace(wake=lambda _: None))
        services = checkout_services(app.database, panel, payments, app.settings, "example_bot")
        app.dispatcher = compose(
            app.bot, app.database, app.settings, panel=panel, checkout=services
        )
        await app.text("/subscriptions")
        message = app.session.card_id
        if used == volume:
            assert "Трафик исчерпан" in app.card_text()
        await app.click("change")
        await app.click("next")
        assert (await app.view()).state.params["page"] == 1
        label = app.session.markup.inline_keyboard[0][0].text
        assert "до конца срока" in label
        assert "30 дн." not in label
        await app.click("select_0")
        assert (await app.view()).state.route == VERIFY
        assert "Дата окончания не изменится" in app.card_text()
        assert "комиссия" not in app.card_text()
        async with app.database.transaction() as connection:
            await connection.execute("UPDATE catalog_offers SET state='hidden' WHERE key='item6'")
        await app.click("back")
        restored = (await app.view()).state
        assert restored.route == OPTIONS
        assert restored.params["page"] == 0
        assert "select_0" in restored.actions
        assert "next" not in restored.actions
        await app.click("back")
        await app.click("renew")
        await app.click("select_0")
        if used == 1000:
            # The offer keeps the current cycle and cannot restore any capacity.
            assert (await app.view()).state.route == OPTIONS
            assert not creator.calls
            return
        assert app.card_text().count("Synthetic example") == 1
        assert "Оплаченные дни добавятся" in app.card_text()
        assert "комиссия" in app.card_text()
        assert app.session.card_id == message
        assert not creator.calls
    finally:
        await app.bot.session.close()


async def test_trial_conversion_names_the_link_that_will_stay_with_the_customer(checkout):
    content = ContentRepository(checkout.database)
    await content.seed(stock())
    checkout.admission.trial = trial(checkout)
    review = await CheckoutViews(SqlCopy(content)).review(await proposal(checkout))
    assert "Тест «new-trial-client» станет платной подпиской" in review.body.text
    assert "Ссылка сохранится" in review.body.text
    assert "Дни и трафик теста не прибавятся" in review.body.text
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_recovered_dispute_is_visible_on_order_and_both_history_cards(checkout):
    content = ContentRepository(checkout.database)
    await content.seed(stock())
    copy = SqlCopy(content)
    invoice = await issue(checkout, await order_for(checkout))
    assert (await reconcile(checkout, invoice)).receipt
    panel, service = service_for(checkout)
    await PaidPurchaseWorker(service).apply_pending()
    checkout.clock.now += timedelta(hours=6)
    await PaymentRecovery(checkout.database, lambda actor: actor == 200).recover(
        200,
        invoice.order.id,
        invoice.order.customer_ref,
        invoice.reference.expected.transaction_id,
        response(invoice, "DISPUTED"),
        now=checkout.clock.now,
    )
    history = History(checkout.database, lambda actor: actor == 200)
    views = PaymentViews(history, copy, manual=True)
    problem = (await history.page(200, staff=True, mode=Mode.PROBLEMS)).records[0]
    own = (await history.page(100, staff=False)).records[0]
    staff = await views.record(problem, True)
    assert "Ответ провайдера: DISPUTED" in staff.body.text
    assert "CONFIRMED" not in staff.body.text
    customer = await views.record(own, False)
    assert "DISPUTED" not in customer.body.text
    detail = await views.more(problem, None)
    checked = await copy.format_time(checkout.clock.now, "admin.profile.date_format")
    assert f"Проверен: {checked}" in detail.body.text
    for screen in (
        await CheckoutViews(copy).payment(own.value, now=checkout.clock.now, back=True),
        customer,
        staff,
    ):
        assert "Заказ исполнен. Платёж на проверке." in screen.body.text
        assert "Повторно платить не нужно." in screen.body.text
        assert not {"manual", "retry", "issue"} & screen.state.actions.keys()
        assert all(not button.url for row in screen.buttons for button in row)
    assert len(panel.writes) == 1
