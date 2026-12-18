"""Administrative reorder buttons apply a single reviewed adjacent move."""

import pytest
from aiogram.types import User

from sui_bot.catalog.entries import CatalogEntries
from sui_bot.catalog.models import OfferMetadata, SaleState
from sui_bot.catalog.queries import CatalogQueries
from tests.support.catalog_ledger import CatalogDrafts
from tests.support.telegram_app import NOW, create_harness
from tests.test_catalog_browser import directory
from tests.test_catalog_drafts import TERMS


@pytest.fixture
async def app(tmp_path):
    harness = await create_harness(tmp_path, test_users=(2,))
    try:
        yield harness
    finally:
        await harness.bot.session.close()


async def create_offers(app):
    drafts = CatalogDrafts(app.database)
    for key in ("first", "second", "third"):
        await drafts.create(key, OfferMetadata(title=key.title()), now=NOW)
    await directory(app)
    return CatalogQueries(app.database)


async def test_mixed_sale_states_move_through_legacy_ties_with_stable_keys(app):
    catalog = await create_offers(app)
    async with app.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET position=0")
        await connection.execute("UPDATE catalog_offers SET state='hidden' WHERE key='first'")
        await connection.execute("UPDATE catalog_offers SET state='published' WHERE key='second'")
    await app.click("offer_1")
    before = await app.view()
    move = app.button_data("move_up")
    await app.click("move_up", actor=User(id=2, is_bot=False, first_name="Example customer"))
    assert [row.key for row in (await catalog.offers()).items] == ["first", "second", "third"]
    await app.click("move_up")
    saved = await app.view()
    assert saved.message_id == before.message_id
    assert saved.parent_token == before.parent_token
    assert "move_up" not in saved.state.actions
    await app.click("move_up", data=move)
    values = (await catalog.offers()).items
    assert [row.key for row in values] == ["second", "first", "third"]
    assert [row.state for row in values] == [SaleState.PUBLISHED, SaleState.HIDDEN, SaleState.DRAFT]
    await app.click("back")
    await app.click("offer_0")
    assert (await app.view()).state.params["key"] == "second"


async def test_changed_neighbor_cannot_be_substituted_on_old_move_button(app):
    catalog = await create_offers(app)
    await app.click("offer_0")
    assert (await app.view()).state.actions["move_down"]["neighbor"] == "second"
    async with app.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET position=3 WHERE key='second'")
    await app.click("move_down")
    assert [row.key for row in (await catalog.offers()).items] == ["first", "third", "second"]
    await app.click("refresh")
    assert (await app.view()).state.actions["move_down"]["neighbor"] == "third"
    await app.click("move_down")
    assert [row.key for row in (await catalog.offers()).items] == ["third", "first", "second"]


async def test_moving_a_period_preserves_terms_and_does_not_reorder_another_offer(app):
    drafts = CatalogDrafts(app.database)
    for key in ("example", "other"):
        await drafts.create(key, OfferMetadata(title=key.title()), now=NOW)
        for revision, period in enumerate(("month", "quarter"), start=1):
            await drafts.add_period(
                key, period, TERMS, expected_revision=revision, now=NOW, enabled=revision == 1
            )
    entries = CatalogEntries(app.database)
    original = await entries.get("example")
    other = await entries.get("other")
    await directory(app)
    await app.click("offer_0")
    await app.click("periods")
    await app.click("period_1")
    await app.click("move_up")
    current = await entries.get("example")
    assert [period.key for period in current.periods] == ["quarter", "month"]
    assert [period.terms for period in current.periods] == [
        period.terms for period in original.periods
    ]
    assert [period.enabled for period in current.periods] == [False, True]
    assert await entries.get("other") == other
    await app.click("back")
    await app.click("period_0")
    assert (await app.view()).state.params["period_key"] == "quarter"
