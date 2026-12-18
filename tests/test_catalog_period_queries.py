"""Draft period projections retain every ordered/disabled period and exact offer scope."""

import pytest

from sui_bot.catalog.models import CatalogUnavailable, OfferMetadata, PeriodTerms
from sui_bot.catalog.periods.queries import PeriodQueries
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.support.catalog_ledger import CatalogDrafts
from tests.test_catalog_drafts import NOW


@pytest.fixture
async def catalog(tmp_path):
    database = Database(tmp_path / "period-queries.sqlite")
    await migrate(database)
    drafts = CatalogDrafts(database)
    for key in ("example", "other"):
        await drafts.create(key, OfferMetadata(title=key), now=NOW)
    return drafts, PeriodQueries(database)


async def test_equal_position_keyset_reaches_all_periods_with_actual_count_and_parent_revision(
    catalog,
):
    drafts, queries = catalog
    for index in range(7):
        await drafts.add_period(
            "example",
            f"period_{index}",
            PeriodTerms(days=30 + index, price_minor=10000 + index, quota_bytes=None),
            expected_revision=index + 1,
            enabled=index % 2 == 0,
            now=NOW,
        )
    async with drafts.database.transaction() as connection:
        await connection.execute("UPDATE catalog_periods SET position=2 WHERE offer_key='example'")
    found, after = [], None
    while True:
        page = await queries.page("example", limit=2, after=after)
        assert page.total == 7
        assert page.offer_revision == 8
        found.extend(page.items)
        after = page.next_position
        if after is None:
            break
    assert [period.key for period in found] == [f"period_{index}" for index in range(7)]
    assert [period.enabled for period in found] == [index % 2 == 0 for index in range(7)]
    assert (await queries.page("other")).items == ()
    details = await queries.details("example", "period_3")
    assert details.period == found[3]
    assert details.offer_revision == 8
    assert details.title == "example"


async def test_missing_period_and_live_offer_are_not_administrative_drafts(catalog):
    drafts, queries = catalog
    with pytest.raises(CatalogUnavailable):
        await queries.details("example", "missing")
    with pytest.raises(CatalogUnavailable):
        await queries.page("missing")
    async with drafts.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET state='hidden' WHERE key='example'")
    with pytest.raises(CatalogUnavailable):
        await queries.page("example")
    with pytest.raises(CatalogUnavailable):
        await queries.details("example", "missing")


@pytest.mark.parametrize("limit", [0, 101, True])
async def test_period_projection_limits_are_bounded(catalog, limit):
    _, queries = catalog
    with pytest.raises(ValueError):
        await queries.page("example", limit=limit)
