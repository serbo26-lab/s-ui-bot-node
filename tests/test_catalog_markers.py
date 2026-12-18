"""Real SQL keeps canonical/historical PLAN mappings without registering panel clients."""

import asyncio

import aiosqlite
import pytest
from pydantic import ValidationError

from sui_bot.catalog.markers.models import MarkerConflict
from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.catalog.models import OfferMetadata
from sui_bot.catalog.queries import CatalogQueries
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.support.catalog_ledger import CatalogDrafts
from tests.test_catalog_drafts import NOW


@pytest.fixture
async def catalog(tmp_path):
    database = Database(tmp_path / "markers.sqlite")
    await migrations.migrate(database)
    drafts = CatalogDrafts(database)
    for key in ("sample", "other"):
        await drafts.create(key, OfferMetadata(title="Title " + key), now=NOW)
    return CatalogMarkers(database), drafts


async def test_every_offer_has_one_canonical_marker_and_hidden_access_stays_recognized(catalog):
    aliases, drafts = catalog
    async with drafts.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET state='hidden' WHERE key='sample'")
    values = await aliases.read()
    assert [(value.marker, value.offer_key, value.title) for value in values] == [
        ("other", "other", "Title other"),
        ("sample", "sample", "Title sample"),
    ]


async def test_historical_marker_import_is_idempotent_and_does_not_change_offer(catalog):
    aliases, drafts = catalog
    before = await drafts.get("sample")
    await aliases.add("Old-PLAN_01", "sample")
    await aliases.add("Old-PLAN_01", "sample")
    assert len(await aliases.read()) == 3
    assert (await aliases.read())[0].offer_key == "sample"
    assert await drafts.get("sample") == before
    assert await CatalogMarkers(Database(drafts.database.path)).read() == await aliases.read()


@pytest.mark.parametrize("marker", ["", "invalid marker", "a=b", "[sample]", "sample\n", True, 1])
async def test_invalid_marker_cannot_be_imported(catalog, marker):
    aliases, _ = catalog
    with pytest.raises(ValidationError):
        await aliases.add(marker, "sample")
    assert len(await aliases.read()) == 2


async def test_existing_or_canonical_marker_never_moves_to_another_tariff(catalog):
    aliases, _ = catalog
    await aliases.add("legacy", "sample")
    for marker in ("sample", "legacy"):
        with pytest.raises(MarkerConflict):
            await aliases.add(marker, "other")
    assert {value.marker: value.offer_key for value in await aliases.read()} == {
        "sample": "sample",
        "other": "other",
        "legacy": "sample",
    }


async def test_unknown_offer_does_not_get_created_by_alias_import(catalog):
    aliases, drafts = catalog
    with pytest.raises(aiosqlite.IntegrityError):
        await aliases.add("legacy", "missing")
    assert len(await aliases.read()) == 2
    assert (await CatalogQueries(drafts.database).drafts()).total == 2


async def test_concurrent_alias_import_has_one_target_and_no_overwrite(catalog):
    aliases, _ = catalog
    results = await asyncio.gather(
        aliases.add("legacy", "sample"),
        aliases.add("legacy", "other"),
        return_exceptions=True,
    )
    assert sum(isinstance(value, MarkerConflict) for value in results) == 1
    assert sum(value is None for value in results) == 1
    assert len([value for value in await aliases.read() if value.marker == "legacy"]) == 1


async def test_new_canonical_offer_cannot_shadow_an_existing_historical_alias(catalog):
    aliases, drafts = catalog
    await aliases.add("legacy", "sample")
    with pytest.raises(aiosqlite.IntegrityError):
        await drafts.create("legacy", OfferMetadata(title="Conflicting"), now=NOW)
    assert (await CatalogQueries(drafts.database).drafts()).total == 2


async def test_current_title_updates_without_rewriting_marker_or_client(catalog):
    aliases, drafts = catalog
    await drafts.edit_metadata(
        "sample", OfferMetadata(title="New title"), expected_revision=1, now=NOW
    )
    assert (
        next(value.title for value in await aliases.read() if value.marker == "sample")
        == "New title"
    )
