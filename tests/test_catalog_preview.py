"""Administrative previews use live group facts and never start a purchase."""

from aiogram.types import User

from sui_bot.catalog.entries import CatalogEntries
from sui_bot.catalog.models import OfferMetadata
from sui_bot.content.models import Entity, RichText
from sui_bot.prototype.composition import compose
from sui_bot.telegram.catalog.params import OFFER
from sui_bot.telegram.catalog.preview import PREVIEW
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.catalog_ledger import CatalogDrafts
from tests.support.telegram_app import NOW, create_harness
from tests.test_catalog_browser import directory
from tests.test_catalog_drafts import TERMS
from tests.test_catalog_visibility_browser import setup as setup


async def test_preview_reads_current_group_preserves_format_and_returns_after_restart(setup):
    app, server, panel = setup
    origin = await app.view()
    entries = CatalogEntries(app.database)
    drafts = CatalogDrafts(app.database)
    before_description = RichText("Included features", (Entity("italic", 0, 17),))
    await drafts.edit_metadata(
        "example",
        OfferMetadata(title="Example offer", description=before_description),
        expected_revision=(await entries.get("example")).revision,
        now=NOW,
    )
    saved = await entries.get("example")
    server.change(0, nodes=(1, 2), limit=4)
    await app.click("preview")
    preview = await app.view()
    assert preview.state.route == PREVIEW
    assert preview.parent_token == origin.token
    assert set(preview.state.actions) == {"refresh"}
    assert "Локации: 2" in app.card_text(focused=True)
    assert "Лимит IP: 4" in app.card_text(focused=True)
    assert any(
        entity.type == "italic" for entity in app.session.contents[preview.message_id].entities
    )

    app.dispatcher = compose(app.bot, app.database, app.settings, panel=panel)
    server.change(0, nodes=(1,), limit=0)
    await app.click("refresh", actor=User(id=2, is_bot=False, first_name="Example customer"))
    assert (await app.view()).token == preview.token
    await app.click("refresh")
    assert "Локации: 1" in app.card_text(focused=True)
    assert "Лимит IP: без лимита" in app.card_text(focused=True)
    await app.click("back")
    assert (await app.view()).state.route == OFFER
    assert (await app.view()).parent_token == origin.parent_token
    assert await entries.get("example") == saved
    assert all(call.method == "GET" for call in server.calls)


async def test_missing_group_facts_never_become_zero_locations_or_unlimited_ip(setup):
    app, server, _ = setup
    server.detail_failure = True
    await app.click("preview")
    text = app.card_text(focused=True)
    assert "\n\n\n" not in text
    assert "Локации: нет данных" in text
    assert "Лимит IP: нет данных" in text
    assert "Оплата недоступна" in text
    assert (await app.view()).state.route == PREVIEW


async def test_preview_paginates_enabled_periods_and_long_formatted_copy(tmp_path):
    app = await create_harness(tmp_path)
    drafts = CatalogDrafts(app.database)
    try:
        text = RichText("🌐" * 1200, (Entity("bold", 0, 2400),))
        await drafts.create("example", OfferMetadata(title="Example", description=text), now=NOW)
        for index in range(7):
            await drafts.add_period(
                "example",
                "term_" + str(index),
                TERMS.model_copy(update={"days": 100 + index}),
                expected_revision=index + 1,
                enabled=index != 0,
                now=NOW,
            )
        await directory(app)
        await app.click("offer_0")
        await app.click("preview")
        assert "100 дн." not in app.card_text(focused=True)
        assert "101 дн." in app.card_text(focused=True)
        assert "106 дн." not in app.card_text(focused=True)
        await app.click("period_next")
        assert "106 дн." in app.card_text(focused=True)
        await app.click("text_next")
        assert (await app.view()).state.params["text_page"] == 1
        assert (await app.view()).state.params["period_page"] == 1
        await app.click("period_previous")
        assert "105 дн." in app.card_text(focused=True)
    finally:
        await app.bot.session.close()
