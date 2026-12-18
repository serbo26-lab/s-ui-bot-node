"""Commercial recognition bootstrap never enrolls clients or fabricates paid terms."""

import asyncio
import json

import pytest
from pydantic import ValidationError

from sui_bot.catalog.entries import CatalogEntries
from sui_bot.catalog.markers import importing
from sui_bot.catalog.markers.importing import MarkerSource, import_markers
from sui_bot.catalog.markers.models import MarkerConflict
from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.catalog.models import CatalogConflict, OfferMetadata, SaleState
from sui_bot.content.models import RichText
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.subscriptions.catalog import CustomerSubscriptions
from tests.native_panel_fixtures import detail, summary
from tests.support.catalog_ledger import CatalogDrafts
from tests.test_catalog_drafts import NOW, TERMS
from tests.test_native_subscription_reads import Panel


def source(*offers, server_code="LAB"):
    return MarkerSource.model_validate(
        {"format_version": 1, "server_code": server_code, "offers": list(offers)}
    )


def offer(key="sample", title="Synthetic imported offer"):
    return {"key": key, "title": title}


@pytest.fixture
async def database(tmp_path):
    value = Database(tmp_path / "target.sqlite")
    await migrate(value)
    return value


async def snapshot(database):
    async with database.connect() as connection:
        result = {}
        for table in ("catalog_offers", "catalog_periods", "catalog_plan_markers"):
            async with connection.execute("SELECT * FROM " + table + " ORDER BY 1,2") as cursor:
                result[table] = [tuple(row) for row in await cursor.fetchall()]
        return result


async def test_batch_is_draft_only_and_repeated_restart_import_is_exact_noop(database):
    original = source(offer(), offer("other", "Other imported offer"))
    result = await import_markers(database, original, now=NOW)
    assert (result.created, result.existing) == (2, 0)
    saved = await snapshot(database)
    result = await import_markers(Database(database.path), original, now=NOW)
    assert (result.created, result.existing) == (0, 2)
    assert await snapshot(database) == saved
    card = await CatalogEntries(database).get("sample")
    assert card.state == SaleState.DRAFT
    assert card.periods == ()
    assert {row.marker: row.offer_key for row in await CatalogMarkers(database).read()} == {
        "sample": "sample",
        "sample_LAB": "sample",
        "other": "other",
        "other_LAB": "other",
    }


async def test_existing_hidden_offer_keeps_prices_entities_revision_and_visibility(database):
    drafts = CatalogDrafts(database)
    await drafts.create(
        "sample",
        OfferMetadata(title=offer()["title"], description=RichText("Existing text")),
        now=NOW,
    )
    await drafts.add_period("sample", "month", TERMS, expected_revision=1, now=NOW)
    async with database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET state='hidden'")
    before = await CatalogEntries(database).get("sample")
    counts = await import_markers(database, source(offer()), now=NOW)
    assert counts.existing == 1
    assert counts.created == 0
    assert await CatalogEntries(database).get("sample") == before


async def test_changed_existing_title_aborts_every_new_offer(database):
    await CatalogDrafts(database).create("sample", OfferMetadata(title="Newer title"), now=NOW)
    before = await snapshot(database)
    batch = source(offer("first"), offer())
    with pytest.raises(CatalogConflict):
        await import_markers(database, batch, now=NOW)
    assert await snapshot(database) == before


async def test_alias_collision_rolls_back_whole_batch(database):
    await CatalogDrafts(database).create("owner", OfferMetadata(title="Existing owner"), now=NOW)
    await CatalogMarkers(database).add("sample_LAB", "owner")
    before = await snapshot(database)
    batch = source(offer("first"), offer())
    with pytest.raises(MarkerConflict):
        await import_markers(database, batch, now=NOW)
    assert await snapshot(database) == before


async def test_interrupted_batch_has_no_partial_labels_and_can_retry(database, monkeypatch):
    original = importing.add
    calls = 0

    async def interrupted(*args):
        nonlocal calls
        calls += 1
        await original(*args)
        if calls == 3:
            raise asyncio.CancelledError()

    before = await snapshot(database)
    batch = source(offer(), offer("other"))
    with monkeypatch.context() as scoped:
        scoped.setattr(importing, "add", interrupted)
        with pytest.raises(asyncio.CancelledError):
            await import_markers(database, batch, now=NOW)
    assert await snapshot(database) == before
    assert (await import_markers(database, batch, now=NOW)).created == 2


async def test_parallel_retries_import_once(database):
    batch = source(offer(), offer("other"))
    counts = await asyncio.gather(*(import_markers(database, batch, now=NOW) for _ in range(2)))
    assert sorted(result.created for result in counts) == [0, 2]
    assert len((await snapshot(database))["catalog_offers"]) == 2


async def test_import_makes_existing_manual_and_paid_desc_readable_without_identity_rows(database):
    await import_markers(database, source(offer()), now=NOW)
    descriptions = [
        "TGID=100 PLAN=sample_LAB",
        "MANUAL=1 TGID=100 PLAN=sample",
        "",
        "TGID=100",
        "TGID=100 PLAN=unknown",
        "TGID=100 PLAN=sample TEST",
    ]
    panel = Panel(
        [summary(id=10 + i, desc=text) for i, text in enumerate(descriptions)],
        selected=detail(desc=descriptions[0]),
    )
    service = CustomerSubscriptions(panel, CatalogMarkers(database))
    card = await service.read(100)
    assert card.access.client.id == 10
    assert card.total == 2
    assert card.next_id == 11
    panel.selected = panel.selected.model_validate(detail(id=11, desc=descriptions[1]))
    assert (await service.read(100, 11)).access.client.id == 11
    async with database.connect() as connection:
        for table in ("customers", "commercial_orders"):
            async with connection.execute("SELECT COUNT(*) FROM " + table) as cursor:
                assert (await cursor.fetchone())[0] == 0


@pytest.mark.parametrize(
    "data",
    [
        {"format_version": 2, "server_code": "LAB", "offers": [offer()]},
        {"format_version": 1, "server_code": "", "offers": [offer()]},
        {"format_version": 1, "server_code": "LAB", "offers": []},
        {"format_version": 1, "server_code": "LAB", "offers": [offer(), offer()]},
        {"format_version": 1, "server_code": "x", "offers": [offer(), offer("sample_x")]},
        {"format_version": 1, "server_code": "LAB", "offers": [offer("test")]},
        {"format_version": 1, "server_code": "LAB", "offers": [offer("trial")]},
        {"format_version": 1, "server_code": "LAB", "offers": [offer(title="")]},
        {"format_version": 1, "server_code": "LAB", "offers": [offer(key="MixedCASE")]},
        {"format_version": 1, "server_code": "LAB", "offers": [offer() | {"tgid": 100}]},
    ],
)
def test_invalid_ambiguous_or_trial_source_is_rejected_without_including_input(data):
    with pytest.raises(ValidationError) as error:
        MarkerSource.model_validate(data)
    assert "input_value" not in str(error.value)


def test_bounded_source_read(tmp_path):
    path = tmp_path / "source.json"
    path.write_text(json.dumps({"format_version": 1, "server_code": "LAB", "offers": [offer()]}))
    assert MarkerSource.read(path, directory=tmp_path) == source(offer())
    path.write_bytes(b" " * (importing.MAX_SOURCE_BYTES + 1))
    with pytest.raises(ValueError, match="size limit"):
        MarkerSource.read(path, directory=tmp_path)


async def test_exact_historical_aliases_are_imported_without_suffix_guessing(database):
    batch = source(offer() | {"aliases": ["Old-PLAN", "sample_PREVIOUS", "Old-PLAN"]})
    await import_markers(database, batch, now=NOW)
    assert {row.marker for row in await CatalogMarkers(database).read()} == {
        "sample",
        "sample_LAB",
        "Old-PLAN",
        "sample_PREVIOUS",
    }
    ambiguous = {
        "format_version": 1,
        "server_code": "LAB",
        "offers": [offer() | {"aliases": ["other"]}, offer("other")],
    }
    with pytest.raises(ValidationError, match="ambiguous"):
        MarkerSource.model_validate(ambiguous)


def test_source_path_cannot_escape_trusted_directory(tmp_path):
    trusted = tmp_path / "trusted"
    trusted.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text("{}")
    traversal = trusted / ".." / outside.name
    with pytest.raises(ValueError, match="outside the trusted"):
        MarkerSource.read(traversal, directory=trusted)
    with pytest.raises(ValueError, match="outside the trusted"):
        MarkerSource.read(trusted, directory=trusted)
