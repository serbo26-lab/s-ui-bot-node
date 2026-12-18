"""Publication confirmation uses actual routing and bot SQL with read-only native HTTP."""

import httpx
import pytest
from aiogram.types import User

from sui_bot.catalog.entries import CatalogEntries
from sui_bot.catalog.models import OfferMetadata, SaleState
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.prototype.composition import compose
from sui_bot.telegram.catalog.params import DIRECTORY, OFFER, VISIBILITY
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.catalog_ledger import CatalogDrafts
from tests.support.panel_groups import GroupServer
from tests.support.telegram_app import NOW, create_harness
from tests.test_catalog_drafts import TERMS
from tests.test_catalog_period_browser import configure, field


@pytest.fixture
async def setup(tmp_path, native_settings):
    server = GroupServer()
    server.change(0, nodes=(2,))
    async with NativePanelClient(native_settings, transport=httpx.MockTransport(server)) as panel:
        app = await create_harness(tmp_path, panel=panel, test_users=(2,))
        drafts = CatalogDrafts(app.database)
        await drafts.create("example", OfferMetadata(title="Example offer"), now=NOW)
        await drafts.add_period("example", "month", TERMS, expected_revision=1, now=NOW)
        await app.text("/admin")
        await app.click("sales")
        await app.click("catalog")
        await app.click("offer_0")
        await app.click("groups")
        await app.click("group_0")
        await app.click("save")
        try:
            yield app, server, panel
        finally:
            await app.bot.session.close()


def alert(app):
    return next(
        call.text
        for call in reversed(app.session.calls)
        if call.__api_method__ == "answerCallbackQuery"
    )


async def test_cancel_confirm_repeat_and_hiding_preserve_offer_terms_and_directory(setup):
    app, server, _ = setup
    entries = CatalogEntries(app.database)
    original = await entries.get("example")
    origin = await app.view()
    message = origin.message_id
    await app.click("publish")
    assert (await app.view()).state.route == VISIBILITY
    assert (await entries.get("example")).state == SaleState.DRAFT
    assert "Exact group 00" in app.card_text(focused=True)
    await app.click("back")
    assert (await app.view()).state.route == OFFER
    assert (await entries.get("example")).state == SaleState.DRAFT
    await app.click("publish")
    repeated = app.button_data("save")
    await app.click("save")
    published = await entries.get("example")
    assert published.state == SaleState.PUBLISHED
    assert published.periods == original.periods
    assert published.metadata == original.metadata
    assert (await app.view()).message_id == message
    assert (await app.view()).parent_token == origin.parent_token
    assert "В продаже" in app.card_text(focused=True)
    await app.click("save", data=repeated)
    assert await entries.get("example") == published
    await app.click("back")
    assert (await app.view()).state.route == DIRECTORY
    assert app.button_data("offer_0")
    await app.click("offer_0")
    server.failure = True
    calls = len(server.calls)
    await app.click("hide")
    await app.click("save")
    hidden = await entries.get("example")
    assert hidden.state == SaleState.HIDDEN
    assert hidden.periods == original.periods
    assert len(server.calls) == calls
    assert "Скрыт из продажи" in app.card_text(focused=True)


async def test_restart_review_revalidates_current_group_before_publication(setup):
    app, server, panel = setup
    await app.click("publish")
    review = await app.view()
    app.dispatcher = compose(app.bot, app.database, app.settings, panel=panel)
    server.change(0, nodes=(1,))
    await app.click("save")
    assert (await CatalogEntries(app.database).get("example")).state == SaleState.DRAFT
    assert (await app.view()).token == review.token
    assert "изменились" in alert(app)
    await app.click("back")
    await app.click("publish")
    await app.click("save")
    assert (await CatalogEntries(app.database).get("example")).state == SaleState.PUBLISHED


@pytest.mark.parametrize("change", ["empty", "disabled", "mixed"])
async def test_unassignable_group_stays_visible_as_draft_without_a_publish_review(setup, change):
    app, server, _ = setup
    if change == "empty":
        server.change(0, nodes=())
    elif change == "disabled":
        server.nodes[0]["enable"] = False
    else:
        server.change(0, nodes=(1, 2))
        server.nodes[1]["agent_protocol"] = 1
    await app.click("publish")
    assert (await app.view()).state.route == OFFER
    assert (await CatalogEntries(app.database).get("example")).state == SaleState.DRAFT
    assert "не удалось" in alert(app)


async def test_unavailable_native_read_does_not_publish_or_hide_draft_from_directory(setup):
    app, server, _ = setup
    server.failure = True
    await app.click("publish")
    assert (await app.view()).state.route == OFFER
    assert (await CatalogEntries(app.database).get("example")).state == SaleState.DRAFT
    assert "не удалось" in alert(app)
    await app.click("back")
    assert (await app.view()).state.route == DIRECTORY
    assert app.button_data("offer_0")


async def test_concurrent_offer_edit_invalidates_review_and_other_actor_cannot_confirm(setup):
    app, _, _ = setup
    entries = CatalogEntries(app.database)
    original = await entries.get("example")
    await app.click("publish")
    review = await app.view()
    await app.click("save", actor=User(id=2, is_bot=False, first_name="Example customer"))
    assert (await entries.get("example")).state == SaleState.DRAFT
    assert (await app.view()).token == review.token
    await CatalogDrafts(app.database).edit_metadata(
        "example",
        OfferMetadata(title="Changed example"),
        expected_revision=original.revision,
        now=NOW,
    )
    await app.click("save")
    assert (await entries.get("example")).state == SaleState.DRAFT
    assert "изменились" in alert(app)
    await app.click("back")
    assert "Changed example" in app.card_text(focused=True)


async def test_published_metadata_and_period_price_can_be_edited_through_existing_forms(setup):
    app, _, _ = setup
    await app.click("publish")
    await app.click("save")
    await app.click("title")
    await app.text("Updated example offer")
    await app.click("save")
    assert "Updated example offer" in app.card_text(focused=True)
    assert "groups" not in (await app.view()).state.actions
    await app.click("periods")
    assert "В продаже" in app.card_text(focused=True)
    await app.click("period_0")
    await app.click("edit")
    await field(app, "price", "123,45")
    await app.click("save")
    current = await CatalogEntries(app.database).get("example")
    assert current.state == SaleState.PUBLISHED
    assert current.periods[0].terms.price_minor == 12345
    assert current.periods[0].terms.days == TERMS.days
    await app.click("back")
    await app.click("back")
    assert (await app.view()).state.route == OFFER
    assert app.button_data("hide")


@pytest.mark.parametrize("hidden", [False, True])
async def test_last_renewal_period_cannot_be_disabled_and_failed_save_rolls_back(setup, hidden):
    app, server, _ = setup
    await app.click("publish")
    await app.click("save")
    if hidden:
        await app.click("hide")
        await app.click("save")
    entries = CatalogEntries(app.database)
    original = await entries.get("example")
    server.failure = True
    await app.click("periods")
    await app.click("period_0")
    await app.click("edit")
    await app.click("disable")
    await app.click("save")
    assert "хотя бы один период" in alert(app)
    assert await entries.get("example") == original
    await app.click("back")
    await app.click("back")
    await app.click("new")
    await configure(app, quota=None)
    await app.click("save")
    await app.click("back")
    await app.click("period_0")
    await app.click("edit")
    await app.click("disable")
    await app.click("save")
    updated = await entries.get("example")
    assert updated.state == original.state
    assert [period.enabled for period in updated.periods] == [False, True]
    assert updated.periods[0].key == original.periods[0].key
    assert updated.periods[0].terms == original.periods[0].terms


async def test_last_period_withdrawn_before_review_cannot_publish_empty_offer(setup):
    app, server, _ = setup
    entries = CatalogEntries(app.database)
    offer = await entries.get("example")
    await CatalogDrafts(app.database).edit_period(
        "example",
        "month",
        offer.periods[0].terms,
        expected_revision=offer.revision,
        enabled=False,
        now=NOW,
    )
    await app.click("refresh")
    calls = len(server.calls)
    await app.click("publish")
    assert (await app.view()).state.route == OFFER
    assert (await entries.get("example")).state == SaleState.DRAFT
    assert len(server.calls) == calls
    assert "не удалось" in alert(app)


async def test_close_retires_review_and_old_confirmation_cannot_publish(setup):
    app, _, _ = setup
    await app.click("publish")
    old_save = app.button_data("save")
    await app.click("close")
    await app.click("save", data=old_save)
    assert (await CatalogEntries(app.database).get("example")).state == SaleState.DRAFT
    assert alert(app) == (await ContentRepository(app.database).get("navigation.unavailable")).text


async def test_native_failure_after_review_retains_draft_and_contextual_return(setup):
    app, server, _ = setup
    await app.click("publish")
    server.failure = True
    await app.click("save")
    assert (await CatalogEntries(app.database).get("example")).state == SaleState.DRAFT
    assert (await app.view()).state.route == VISIBILITY
    assert "не удалось" in alert(app)
    await app.click("back")
    assert (await app.view()).state.route == OFFER
