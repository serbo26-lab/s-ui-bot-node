"""Exercise the customer router, published catalog and stale navigation together."""

from sui_bot.catalog.entries import CatalogEntries
from sui_bot.catalog.models import OfferMetadata
from sui_bot.catalog.queries import CatalogQueries
from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.prototype.composition import compose
from sui_bot.telegram.catalog.preview import SALE_CARD
from sui_bot.telegram.catalog.public import PUBLIC
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.catalog_ledger import CatalogDrafts
from tests.support.telegram_app import NOW, create_harness
from tests.test_catalog_drafts import TERMS
from tests.test_catalog_visibility_browser import alert
from tests.test_catalog_visibility_browser import setup as setup


async def test_public_offer_lists_enabled_periods_and_reads_latest_native_terms(setup):
    app, server, panel = setup
    entries = CatalogEntries(app.database)
    drafts = CatalogDrafts(app.database)
    await drafts.add_period(
        "example",
        "disabled",
        TERMS.model_copy(update={"days": 192}),
        expected_revision=(await entries.get("example")).revision,
        now=NOW,
        enabled=False,
    )
    await drafts.create("unsold", OfferMetadata(title="Other draft"), now=NOW)
    await app.click("refresh")
    await app.click("publish")
    await app.click("save")
    saved = await entries.get("example")
    calls = len(server.calls)
    await app.text("🛍 Купить подписку")
    assert (await app.view()).state.route == PUBLIC
    assert (await app.view()).state.actions == {"offer_0": {"key": "example"}}
    assert len(server.calls) == calls
    assert (await CatalogQueries(app.database).saleable("other-panel")).items == ()
    origin = await app.view()
    server.change(0, nodes=(1, 2), limit=7)
    await app.click("offer_0")
    assert (await app.view()).state.route == SALE_CARD
    assert (await app.view()).parent_token == origin.token
    assert "Лимит IP: 7" in app.card_text(focused=True)
    assert "Локации: 2" in app.card_text(focused=True)
    assert "192 дн." not in app.card_text(focused=True)
    assert "Покупка пока недоступна" in app.card_text(focused=True)
    assert "refresh" not in (await app.view()).state.actions

    app.dispatcher = compose(app.bot, app.database, app.settings, panel=panel)
    server.detail_failure = True
    await app.click("back")
    await app.click("offer_0")
    assert "Локации: нет данных" in app.card_text(focused=True)
    await app.click("back")
    assert (await app.view()).state.route == PUBLIC
    assert await entries.get("example") == saved
    async with (
        app.database.connect() as connection,
        connection.execute("SELECT 1 FROM commercial_orders") as cursor,
    ):
        assert await cursor.fetchone() is None


async def test_old_offer_actions_stop_when_sales_are_disabled_or_an_offer_is_hidden(setup):
    app, server, _ = setup
    await app.click("publish")
    await app.click("save")
    await app.text("/catalog")
    repository = FeatureRepository(app.database)
    current = await repository.get()
    await repository.configure(Feature.CATALOG, False, expected_revision=current.revision)
    calls = len(server.calls)
    await app.click("offer_0")
    assert "тариф сейчас недоступен" in alert(app)
    assert len(server.calls) == calls

    current = await repository.get()
    await repository.configure(Feature.CATALOG, True, expected_revision=current.revision)
    await app.click("offer_0")
    await app.click("back")
    async with app.database.transaction() as connection:
        await connection.execute(
            "UPDATE catalog_offers SET state='hidden',revision=revision+1 WHERE key='example'"
        )
    await app.click("offer_0")
    assert "тариф сейчас недоступен" in alert(app)
    await app.text("/catalog")
    assert not (await app.view()).state.actions
    assert "Сейчас нет доступных тарифов" in app.card_text(focused=True)


async def test_legacy_invoice_button_opens_real_storefront_in_a_new_message(tmp_path):
    app = await create_harness(tmp_path)
    try:
        await app.click("invoice:month", data="demo:invoice:month", message_id=10)
        assert (await app.view()).state.route == PUBLIC
        assert (await app.view()).message_id != 10
        assert "Сейчас нет доступных тарифов" in app.card_text(focused=True)
    finally:
        await app.bot.session.close()
