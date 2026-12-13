"""Draft count, bounded keyset traversal and live-offer exclusion use actual SQL."""

import pytest

from sui_bot.catalog.models import CatalogUnavailable, OfferMetadata, PeriodTerms
from sui_bot.catalog.queries import CatalogQueries
from tests.test_catalog_drafts import NOW
from tests.test_catalog_drafts import drafts as drafts


async def test_all_tied_positions_are_reachable_in_stable_key_order(drafts):
    for index in reversed(range(5)):
        await drafts.create("key_" + str(index), OfferMetadata(title="Synthetic"), now=NOW)
    async with drafts.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET position=0")
    queries = CatalogQueries(drafts.database)
    keys, after = [], None
    while True:
        page = await queries.drafts(limit=2, after=after)
        assert page.total == 5
        keys.extend(item.key for item in page.items)
        after = page.next_position
        if after is None:
            break
    assert keys == ["key_" + str(index) for index in range(5)]


async def test_draft_projection_excludes_live_offers_and_reports_actual_period_count(drafts):
    for key in ("draft", "hidden", "published"):
        await drafts.create(key, OfferMetadata(title=key), now=NOW)
    async with drafts.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET state=key WHERE key<>'draft'")
    terms = PeriodTerms(days=30, price_minor=10000, quota_bytes=None)
    await drafts.add_period("draft", "first", terms, expected_revision=1, now=NOW)
    await drafts.add_period("draft", "second", terms, expected_revision=2, now=NOW, enabled=False)
    queries = CatalogQueries(drafts.database)
    page = await queries.drafts()
    assert page.total == 1
    assert page.items[0].period_count == 2
    header = await queries.header("draft")
    assert header.period_count == 2
    assert header.revision == 3
    with pytest.raises(CatalogUnavailable):
        await queries.header("published")


@pytest.mark.parametrize("limit", [0, 101, True])
async def test_invalid_page_size_does_not_read_an_unbounded_catalog(drafts, limit):
    queries = CatalogQueries(drafts.database)
    with pytest.raises(ValueError):
        await queries.drafts(limit=limit)
