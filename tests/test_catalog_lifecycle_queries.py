"""Publishing and hiding never remove an offer from the administrative read model."""

import pytest

from sui_bot.catalog.models import CatalogUnavailable, OfferMetadata, SaleState
from sui_bot.catalog.periods.queries import PeriodQueries
from sui_bot.catalog.queries import CatalogQueries
from tests.test_catalog_publication import catalog as catalog
from tests.test_catalog_publication import preview


async def test_publication_and_hiding_remain_readable_without_reopening_draft_mutations(catalog):
    queries = CatalogQueries(catalog.database)
    before = await catalog.entries.get("example")
    for state in (SaleState.PUBLISHED, SaleState.HIDDEN):
        offer = await catalog.service.confirm(catalog.origin, await preview(catalog, state))
        page = await queries.offers()
        assert page.total == 1
        assert page.items[0].state == state
        header = await queries.offer_header("example")
        assert header.state == state
        assert header.revision == offer.revision
        assert header.metadata == before.metadata
        assert header.period_count == len(before.periods)
        assert (await queries.drafts()).total == 0
        with pytest.raises(CatalogUnavailable):
            await queries.header("example")
        assert (await catalog.entries.get("example")).periods == before.periods


async def test_mixed_states_with_tied_positions_are_reachable_once_in_stable_order(catalog):
    now = catalog.clock.now
    await catalog.drafts.create("another", OfferMetadata(title="Another example"), now=now)
    await catalog.drafts.create("last", OfferMetadata(title="Last example"), now=now)
    await catalog.service.confirm(catalog.origin, await preview(catalog))
    async with catalog.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET position=0")
        await connection.execute("UPDATE catalog_offers SET state='hidden' WHERE key='last'")
    queries = CatalogQueries(catalog.database)
    first = await queries.offers(limit=2)
    assert first.total == 3
    assert [item.key for item in first.items] == ["another", "example"]
    assert first.next_position is not None
    last = await queries.offers(limit=2, after=first.next_position)
    assert [item.key for item in last.items] == ["last"]
    assert last.items[0].state == SaleState.HIDDEN
    assert last.next_position is None
    assert (await queries.drafts()).items[0].key == "another"


async def test_missing_offer_and_invalid_page_size_remain_explicit(catalog):
    queries = CatalogQueries(catalog.database)
    with pytest.raises(CatalogUnavailable):
        await queries.offer_header("missing")
    for limit in (0, 101, True):
        with pytest.raises(ValueError):
            await queries.offers(limit=limit)


async def test_catalog_lists_the_saved_group_and_counts_available_periods(catalog):
    original = await catalog.entries.get("example")
    await catalog.drafts.add_period(
        "example",
        "retired",
        original.periods[0].terms,
        expected_revision=original.revision,
        now=catalog.clock.now,
        enabled=False,
    )
    await catalog.service.confirm(catalog.origin, await preview(catalog))
    queries = CatalogQueries(catalog.database)
    summary = (await queries.offers()).items[0]
    header = await queries.offer_header("example")
    for item in (summary, header):
        assert item.group_name == "Exact group"
        assert item.period_count == 2
        assert item.available_periods == 1


async def test_live_period_reads_preserve_terms_without_permitting_draft_only_writes(catalog):
    original = await catalog.entries.get("example")
    await catalog.service.confirm(catalog.origin, await preview(catalog))
    queries = PeriodQueries(catalog.database)
    page = await queries.offer_page("example")
    assert page.state == SaleState.PUBLISHED
    assert page.items == original.periods
    details = await queries.offer_details("example", original.periods[0].key)
    assert details.state == SaleState.PUBLISHED
    assert details.period == original.periods[0]
    with pytest.raises(CatalogUnavailable):
        await queries.page("example")
    with pytest.raises(CatalogUnavailable):
        await catalog.drafts.edit_period(
            "example",
            original.periods[0].key,
            original.periods[0].terms,
            expected_revision=page.offer_revision,
            enabled=False,
            now=catalog.clock.now,
        )
    assert (await queries.offer_page("example")).items == original.periods
