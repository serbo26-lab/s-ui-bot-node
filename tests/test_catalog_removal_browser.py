"""Physical removal protects purchased terms and current native access."""

import httpx
import pytest

from sui_bot.catalog.entries import CatalogEntries
from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.catalog.models import CatalogUnavailable, OfferMetadata
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.prototype.composition import compose
from sui_bot.telegram.catalog.params import DIRECTORY, OFFER, PERIOD, PERIODS, REMOVE
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.native_panel_fixtures import envelope, summary
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.catalog_ledger import CatalogDrafts
from tests.support.order_ledger import OrderLedger
from tests.support.telegram_app import NOW, create_harness
from tests.test_catalog_browser import directory
from tests.test_catalog_drafts import TERMS
from tests.test_catalog_visibility_browser import alert
from tests.test_orders import snapshot


class Clients:
    def __init__(self):
        self.cards = []
        self.status = 200
        self.malformed = False
        self.reads = 0
        self.on_read = None

    async def __call__(self, request):
        assert request.method == "GET"
        assert request.url.path.endswith("/clients")
        self.reads += 1
        if self.on_read is not None:
            await self.on_read()
        data = {} if self.malformed else {"clients": self.cards}
        return httpx.Response(self.status, json=envelope(data))


@pytest.fixture
async def setup(tmp_path, native_settings):
    server = Clients()
    async with NativePanelClient(native_settings, transport=httpx.MockTransport(server)) as panel:
        app = await create_harness(tmp_path, panel=panel)
        drafts = CatalogDrafts(app.database)
        await drafts.create("example", OfferMetadata(title="Example offer"), now=NOW)
        await drafts.add_period("example", "month", TERMS, expected_revision=1, now=NOW)
        await directory(app)
        await app.click("offer_0")
        try:
            yield app, server, panel
        finally:
            await app.bot.session.close()


async def test_unused_offer_cancel_restart_confirm_and_replay(setup):
    app, server, panel = setup
    entries = CatalogEntries(app.database)
    before = await entries.get("example")
    await app.click("remove")
    assert (await app.view()).state.route == REMOVE
    await app.click("back")
    assert await entries.get("example") == before
    assert (await app.view()).state.route == OFFER
    await app.click("remove")
    confirmation = app.button_data("save")
    app.dispatcher = compose(app.bot, app.database, app.settings, panel=panel)
    await app.click("save")
    with pytest.raises(CatalogUnavailable):
        await entries.get("example")
    assert (await app.view()).state.route == DIRECTORY
    assert (await CatalogMarkers(app.database).read()) == ()
    await app.click("save", data=confirmation)
    assert server.reads == 3


async def test_access_appearing_during_review_blocks_removal_even_if_expired_and_disabled(setup):
    app, server, _ = setup
    before = await CatalogEntries(app.database).get("example")
    await app.click("remove")
    server.cards = [summary(enable=False, expiry=1, desc="TGID=101 PLAN=example PERIOD=month")]
    await app.click("save")
    assert "нужна для подписок" in alert(app)
    assert await CatalogEntries(app.database).get("example") == before
    assert (await app.view()).state.route == REMOVE


async def test_other_current_period_allows_removal_of_an_unused_period(setup):
    app, server, _ = setup
    await CatalogDrafts(app.database).add_period(
        "example", "quarter", TERMS, expected_revision=2, now=NOW
    )
    server.cards = [summary(desc="TGID=101 PLAN=example PERIOD=quarter")]
    await app.click("periods")
    await app.click("period_0")
    await app.click("remove")
    assert (await app.view()).state.route == REMOVE
    await app.click("save")
    assert (await app.view()).state.route == PERIODS
    periods = (await CatalogEntries(app.database).get("example")).periods
    assert [period.key for period in periods] == ["quarter"]
    assert periods[0].terms == TERMS


@pytest.mark.parametrize("failure", ["missing_period", "unavailable", "incomplete"])
async def test_uncertain_usage_cannot_open_a_removal_confirmation(setup, failure):
    app, server, _ = setup
    if failure == "missing_period":
        server.cards = [summary(desc="TGID=101 PLAN=example")]
    elif failure == "unavailable":
        server.status = 503
    else:
        server.malformed = True
    await app.click("periods")
    await app.click("period_0")
    await app.click("remove")
    assert "Не удалось подтвердить" in alert(app)
    assert (await app.view()).state.route == PERIOD


async def test_order_created_after_review_keeps_the_referenced_period(setup):
    app, server, _ = setup
    await app.click("periods")
    await app.click("period_0")
    await app.click("remove")
    customer = await CustomerRepository(app.database).observe(
        TelegramIdentity(telegram_id=101, username=None, first_name="Example buyer"), NOW
    )
    ledger = OrderLedger(app.database)
    saved = []

    async def reserve_during_native_read():
        saved.append(await ledger.reserve(customer.reference, "a" * 32, snapshot(), now=NOW))

    server.on_read = reserve_during_native_read
    await app.click("save")
    assert "нужна для подписок" in alert(app)
    assert (await CatalogEntries(app.database).get("example")).periods[0].key == "month"
    assert await ledger.reserve(customer.reference, "a" * 32, snapshot(), now=NOW) == saved[0]
    assert server.reads == 2


async def test_imported_offer_aliases_are_kept_when_history_is_not_known(setup):
    app, server, _ = setup
    markers = CatalogMarkers(app.database)
    await markers.add("ExampleLegacy", "example")
    await app.click("remove")
    assert "нужна для подписок" in alert(app)
    assert [plan.marker for plan in await markers.read()] == ["ExampleLegacy", "example"]
    assert (await app.view()).state.route == OFFER
    assert server.reads == 0


async def test_hidden_offer_cannot_lose_its_last_renewal_period(setup):
    app, server, _ = setup
    async with app.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET state='hidden'")
    await app.click("periods")
    await app.click("period_0")
    await app.click("remove")
    assert "хотя бы один период" in alert(app)
    assert (await app.view()).state.route == PERIOD
    assert server.reads == 0
