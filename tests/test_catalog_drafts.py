"""Draft transactions, independent terms and immutable commercial keys."""

import asyncio
from datetime import UTC, datetime, timedelta

import aiosqlite
import pytest
from pydantic import ValidationError

from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable, OfferMetadata, PeriodTerms
from sui_bot.content.models import Entity, RichText
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.support.catalog_ledger import CatalogDrafts

NOW = datetime(2026, 12, 12, 10, tzinfo=UTC)
META = OfferMetadata(title="Synthetic offer")
TERMS = PeriodTerms(days=30, price_minor=10000, quota_bytes=None)


@pytest.fixture
async def drafts(tmp_path):
    database = Database(tmp_path / "catalog.sqlite")
    await migrate(database)
    return CatalogDrafts(database)


async def test_new_offer_is_hidden_and_preserves_formatted_sql_content(drafts):
    description = RichText("👩‍💻 Full description", (Entity("bold", 6, 16),))
    metadata = OfferMetadata(title="Synthetic offer", description=description)
    await drafts.create("synthetic", metadata, now=NOW)
    offer = await drafts.get("synthetic")
    assert offer.metadata == metadata
    assert offer.periods == ()
    assert offer.revision == 1
    assert offer.created_at == NOW
    async with (
        drafts.database.connect() as connection,
        connection.execute("SELECT state FROM catalog_offers") as cursor,
    ):
        assert (await cursor.fetchone())[0] == "draft"


async def test_concurrent_same_key_creates_one_offer_without_replacement(drafts):
    outcomes = await asyncio.gather(
        drafts.create("synthetic", META, now=NOW),
        drafts.create("synthetic", META, now=NOW),
        return_exceptions=True,
    )
    assert sum(value is None for value in outcomes) == 1
    assert sum(isinstance(value, CatalogConflict) for value in outcomes) == 1
    assert (await drafts.get("synthetic")).revision == 1


async def test_metadata_edit_has_revision_guard_and_preserves_explicit_empty_body(drafts):
    await drafts.create("synthetic", META, now=NOW)
    await drafts.edit_metadata(
        "synthetic",
        OfferMetadata(title="Renamed"),
        expected_revision=1,
        now=NOW + timedelta(seconds=1),
    )
    stale = OfferMetadata(title="Stale")
    with pytest.raises(CatalogConflict):
        await drafts.edit_metadata("synthetic", stale, expected_revision=1, now=NOW)
    offer = await drafts.get("synthetic")
    assert offer.key == "synthetic"
    assert offer.metadata.title == "Renamed"
    assert offer.metadata.description == RichText("")
    assert offer.revision == 2
    assert offer.updated_at == NOW + timedelta(seconds=1)


async def test_equal_periods_have_independent_price_quota_reset_and_stable_order(drafts):
    await drafts.create("synthetic", META, now=NOW)
    await drafts.add_period("synthetic", "monthly", TERMS, expected_revision=1, now=NOW)
    annual = PeriodTerms(
        days=365, price_minor=99000, quota_bytes=1000, auto_reset=True, reset_days=30
    )
    await drafts.add_period("synthetic", "annual", annual, expected_revision=2, now=NOW)
    before = await drafts.get("synthetic")
    replacement = PeriodTerms(days=90, price_minor=14001, quota_bytes=500)
    await drafts.edit_period(
        "synthetic",
        "monthly",
        replacement,
        enabled=False,
        expected_revision=3,
        now=NOW - timedelta(days=1),
    )
    after = await CatalogDrafts(drafts.database).get("synthetic")
    assert [period.key for period in after.periods] == ["monthly", "annual"]
    assert after.periods[0].terms == replacement
    assert not after.periods[0].enabled
    assert after.periods[0].revision == 2
    assert after.periods[1] == before.periods[1]
    assert after.updated_at == NOW
    assert after.revision == 4
    assert after.periods[0].terms.currency == "RUB"
    assert after.periods[0].terms.scale == 2


async def test_duplicate_period_and_missing_edit_roll_back_parent_revision(drafts):
    await drafts.create("synthetic", META, now=NOW)
    await drafts.add_period("synthetic", "monthly", TERMS, expected_revision=1, now=NOW)
    before = await drafts.get("synthetic")
    with pytest.raises(CatalogConflict):
        await drafts.add_period("synthetic", "monthly", TERMS, expected_revision=2, now=NOW)
    with pytest.raises(CatalogUnavailable):
        await drafts.edit_period(
            "synthetic", "missing", TERMS, expected_revision=2, enabled=True, now=NOW
        )
    assert await drafts.get("synthetic") == before


async def test_concurrent_period_changes_cannot_silently_overwrite_the_aggregate(drafts):
    await drafts.create("synthetic", META, now=NOW)
    outcomes = await asyncio.gather(
        *(
            drafts.add_period("synthetic", key, TERMS, expected_revision=1, now=NOW)
            for key in ("monthly", "annual")
        ),
        return_exceptions=True,
    )
    assert sum(value is None for value in outcomes) == 1
    assert sum(isinstance(value, CatalogConflict) for value in outcomes) == 1
    offer = await drafts.get("synthetic")
    assert len(offer.periods) == 1
    assert offer.revision == 2


async def test_failure_after_touch_does_not_leave_an_advanced_revision_or_partial_period(drafts):
    await drafts.create("synthetic", META, now=NOW)
    async with drafts.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER fail_period BEFORE INSERT ON catalog_periods "
            "BEGIN SELECT RAISE(ABORT,'Synthetic failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError):
        await drafts.add_period("synthetic", "monthly", TERMS, expected_revision=1, now=NOW)
    offer = await drafts.get("synthetic")
    assert offer.revision == 1
    assert offer.periods == ()


@pytest.mark.parametrize("state", ["hidden", "published"])
@pytest.mark.parametrize("operation", ["get", "edit_metadata", "add_period", "edit_period"])
async def test_draft_methods_cannot_be_used_as_unguarded_live_catalog_edits(
    drafts, state, operation
):
    await drafts.create("synthetic", META, now=NOW)
    async with drafts.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET state=?", (state,))
    method = getattr(drafts, operation)
    args = {
        "get": ("synthetic",),
        "edit_metadata": ("synthetic", META),
        "add_period": ("synthetic", "monthly", TERMS),
        "edit_period": ("synthetic", "monthly", TERMS),
    }[operation]
    kwargs = {} if operation == "get" else {"expected_revision": 1, "now": NOW}
    if operation == "edit_period":
        kwargs["enabled"] = True
    with pytest.raises(CatalogUnavailable):
        await method(*args, **kwargs)


@pytest.mark.parametrize("key", ["", "UPPER", "with-space ", "x" * 49, "../other", b"bytes"])
async def test_invalid_key_cannot_create_a_partial_offer(drafts, key):
    with pytest.raises(ValidationError):
        await drafts.create(key, META, now=NOW)


@pytest.mark.parametrize(
    "change",
    [
        {"days": 0},
        {"days": True},
        {"days": 2**63},
        {"price_minor": 0},
        {"price_minor": 1.25},
        {"price_minor": True},
        {"price_minor": 2**63},
        {"quota_bytes": 0},
        {"currency": "USD"},
        {"scale": 3},
        {"auto_reset": True},
        {"reset_days": 30},
        {"auto_reset": True, "reset_days": 30},
        {"quota_bytes": 100, "auto_reset": True},
    ],
)
def test_period_values_reject_ambiguous_prices_durations_and_reset_policies(change):
    values = {"days": 30, "price_minor": 10000, "quota_bytes": None, **change}
    with pytest.raises(ValidationError):
        PeriodTerms(**values)


@pytest.mark.parametrize("title", ["", " ", "Two\nlines", "x" * 257])
def test_offer_name_is_a_real_single_line(title):
    with pytest.raises(ValidationError):
        OfferMetadata(title=title)


@pytest.mark.parametrize("method_name", ["add_period", "edit_period"])
async def test_numeric_enabled_flag_cannot_mutate_a_draft(drafts, method_name):
    await drafts.create("synthetic", META, now=NOW)
    method = getattr(drafts, method_name)
    with pytest.raises(ValueError):
        await method("synthetic", "monthly", TERMS, expected_revision=1, now=NOW, enabled=1)
    assert (await drafts.get("synthetic")).revision == 1


async def test_missing_offer_cannot_be_read_or_created_by_an_edit(drafts):
    with pytest.raises(CatalogUnavailable):
        await drafts.get("missing")
    with pytest.raises(CatalogUnavailable):
        await drafts.edit_metadata("missing", META, expected_revision=1, now=NOW)
