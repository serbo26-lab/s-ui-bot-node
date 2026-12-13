"""Period review, actual SQLite commit/replay, ownership and cross-feature input barriers."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.catalog.editing.interaction import FEATURE as METADATA
from sui_bot.catalog.editing.interaction import CatalogEdits
from sui_bot.catalog.editing.models import EditField
from sui_bot.catalog.editing.store import cancel_context as cancel_metadata
from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable, OfferMetadata, PeriodTerms
from sui_bot.catalog.periods.interaction import FEATURE, PeriodEdits
from sui_bot.catalog.periods.models import PeriodEditUnavailable
from sui_bot.catalog.periods.store import cancel_context
from sui_bot.catalog.periods.values import GIB, PeriodField, PeriodValues
from sui_bot.catalog.repository import CatalogDrafts
from sui_bot.content.models import RichText
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source


@pytest.fixture
async def editor(tmp_path):
    database = Database(tmp_path / "period-editing.sqlite")
    await migrate(database)
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    inputs.register(METADATA, cancel_metadata)
    drafts = CatalogDrafts(database)
    await drafts.create("example", OfferMetadata(title="Synthetic tariff"), now=NOW)
    return PeriodEdits(inputs), drafts, await source(database)


async def configured(edits, origin, *, update=1, revision=1, period_key=None):
    form = await edits.begin(origin, "example", revision, update, period_key=period_key, now=NOW)
    for selected, text in [(PeriodField.DAYS, "30"), (PeriodField.PRICE, "101,25")]:
        update += 1
        form = await edits.select(form.id, 100, form.revision, update, selected, now=NOW)
        context = await edits.inputs.current(100, now=NOW)
        update += 1
        form = (await edits.capture(context, text, update, now=NOW)).form
    return await edits.stage(
        form.id, 100, form.revision, update + 1, PeriodValues.unlimited, now=NOW
    )


async def test_staged_fields_do_not_create_a_period_until_confirmed_and_reconstructed(editor):
    edits, drafts, origin = editor
    form = await configured(edits, origin)
    before = await drafts.get("example")
    assert before.periods == ()
    assert before.revision == 1
    restored = PeriodEdits(edits.inputs)
    assert (await restored.get(form.id, 100, now=NOW)).values == form.values
    key = await restored.save(form.id, 100, form.revision, 7, now=NOW)
    assert key == "period_" + form.id
    saved = await drafts.get("example")
    assert len(saved.periods) == 1
    assert saved.periods[0].terms == PeriodTerms(days=30, price_minor=10125, quota_bytes=None)
    assert saved.revision == 2
    assert await edits.inputs.current(100, now=NOW) is None
    assert await restored.save(form.id, 100, form.revision, 7, now=NOW) == key
    assert await drafts.get("example") == saved


async def test_incomplete_or_pending_field_cannot_be_saved_and_invalid_input_keeps_prompt(editor):
    edits, drafts, origin = editor
    form = await edits.begin(origin, "example", 1, 1, now=NOW)
    with pytest.raises(ValueError):
        await edits.save(form.id, 100, form.revision, 2, now=NOW)
    selected = await edits.select(form.id, 100, form.revision, 2, PeriodField.DAYS, now=NOW)
    with pytest.raises(PeriodEditUnavailable):
        await edits.save(form.id, 100, selected.revision, 3, now=NOW)
    context = await edits.inputs.current(100, now=NOW)
    for update, text in [(3, "30.5"), (4, None)]:
        invalid = await edits.capture(context, text, update, now=NOW)
        assert invalid.invalid
        assert (await edits.inputs.current(100, now=NOW)).awaiting
    accepted = await edits.capture(context, "45", 5, now=NOW)
    assert accepted.form.values.days == 45
    assert not (await edits.inputs.current(100, now=NOW)).awaiting
    with pytest.raises(InputUnavailable):
        await edits.capture(context, "60", 6, now=NOW)
    assert (await drafts.get("example")).periods == ()


async def test_parallel_confirmations_return_one_stable_period_receipt(editor):
    edits, drafts, origin = editor
    form = await configured(edits, origin)
    results = await asyncio.gather(
        *(edits.save(form.id, 100, form.revision, 7, now=NOW) for _ in range(2))
    )
    assert results == [form.period_key] * 2
    assert len((await drafts.get("example")).periods) == 1


async def test_failure_after_catalog_insert_rolls_back_receipt_input_and_parent_revision(editor):
    edits, drafts, origin = editor
    form = await configured(edits, origin)
    context = await edits.inputs.current(100, now=NOW)
    async with drafts.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_period_receipt BEFORE UPDATE ON catalog_period_forms "
            "WHEN NEW.phase='saved' BEGIN SELECT RAISE(ABORT,'injected receipt failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError):
        await edits.save(form.id, 100, form.revision, 7, now=NOW)
    assert await edits.inputs.current(100, now=NOW) == context
    assert (await edits.get(form.id, 100, now=NOW)).phase == "editing"
    original = await drafts.get("example")
    assert original.revision == 1
    assert original.periods == ()
    async with drafts.database.transaction() as connection:
        await connection.execute("DROP TRIGGER reject_period_receipt")
    assert await edits.save(form.id, 100, form.revision, 7, now=NOW) == form.period_key


async def test_edit_changes_only_the_selected_independent_period(editor):
    edits, drafts, origin = editor
    first = await configured(edits, origin)
    await edits.save(first.id, 100, first.revision, 7, now=NOW)
    sibling_terms = PeriodTerms(days=90, price_minor=17500, quota_bytes=25 * GIB)
    await drafts.add_period("example", "sibling", sibling_terms, expected_revision=2, now=NOW)
    form = await edits.begin(origin, "example", 3, 8, period_key=first.period_key, now=NOW)
    form = await edits.stage(
        form.id,
        100,
        form.revision,
        9,
        lambda values: values.capture(PeriodField.QUOTA, "10").reset(True),
        now=NOW,
    )
    with pytest.raises(ValueError):
        await edits.save(form.id, 100, form.revision, 10, now=NOW)
    form = await edits.select(form.id, 100, form.revision, 10, PeriodField.RESET_DAYS, now=NOW)
    context = await edits.inputs.current(100, now=NOW)
    form = (await edits.capture(context, "7", 11, now=NOW)).form
    form = await edits.stage(
        form.id, 100, form.revision, 12, lambda values: values.changed(enabled=False), now=NOW
    )
    await edits.save(form.id, 100, form.revision, 13, now=NOW)
    saved = await drafts.get("example")
    target, sibling = saved.periods
    assert target.key == first.period_key
    assert target.terms == PeriodTerms(
        days=30, price_minor=10125, quota_bytes=10 * GIB, auto_reset=True, reset_days=7
    )
    assert target.revision == 2
    assert not target.enabled
    assert sibling.terms == sibling_terms
    assert sibling.revision == 1


async def test_conflict_keeps_staged_terms_and_cancel_preserves_other_catalog_edits(editor):
    edits, drafts, origin = editor
    form = await configured(edits, origin)
    await drafts.edit_metadata(
        "example", OfferMetadata(title="Concurrent rename"), expected_revision=1, now=NOW
    )
    with pytest.raises(CatalogConflict):
        await edits.save(form.id, 100, form.revision, 7, now=NOW)
    assert (await edits.get(form.id, 100, now=NOW)).values == form.values
    await edits.cancel(form.id, 100, form.revision, 7, now=NOW)
    assert (await drafts.get("example")).metadata.title == "Concurrent rename"
    assert (await drafts.get("example")).periods == ()
    with pytest.raises(PeriodEditUnavailable):
        await edits.get(form.id, 100, now=NOW)


async def test_saved_period_replay_cannot_cancel_metadata_input_or_accept_its_late_answer(editor):
    edits, _, origin = editor
    form = await configured(edits, origin)
    await edits.save(form.id, 100, form.revision, 7, now=NOW)
    metadata = CatalogEdits(edits.inputs)
    newer = await metadata.begin(origin, EditField.NEW, 8, now=NOW)
    context = await edits.inputs.current(100, now=NOW)
    assert await edits.save(form.id, 100, form.revision, 10, now=NOW) == form.period_key
    assert (await edits.inputs.current(100, now=NOW)).id == context.id
    late = RichText("Late answer")
    with pytest.raises(InputUnavailable):
        await metadata.capture(context, late, 9, now=NOW)
    await edits.cancel(form.id, 100, form.revision, 11, now=NOW)
    assert (await edits.inputs.current(100, now=NOW)).id == context.id
    accepted = await metadata.capture(context, RichText("Fresh answer"), 12, now=NOW)
    assert accepted.form.id == newer.id


async def test_bad_origin_or_revision_cannot_cancel_unrelated_input(editor):
    edits, _, origin = editor
    metadata = CatalogEdits(edits.inputs)
    await metadata.begin(origin, EditField.NEW, 1, now=NOW)
    context = await edits.inputs.current(100, now=NOW)
    with pytest.raises(CatalogConflict):
        await edits.begin(origin, "example", 999, 2, now=NOW)
    assert await edits.inputs.current(100, now=NOW) == context
    with pytest.raises(NavigationUnavailable):
        await edits.begin(replace(origin, requires_admin=False), "example", 1, 2, now=NOW)
    assert await edits.inputs.current(100, now=NOW) == context
    await source(edits.inputs.database)
    with pytest.raises(NavigationUnavailable):
        await edits.begin(origin, "example", 1, 2, now=NOW)
    assert await edits.inputs.current(100, now=NOW) == context


async def test_owner_expiry_and_foreign_feature_are_enforced(editor):
    edits, _, origin = editor
    form = await edits.begin(origin, "example", 1, 1, now=NOW)
    with pytest.raises(PeriodEditUnavailable):
        await edits.get(form.id, 101, now=NOW)
    with pytest.raises(PeriodEditUnavailable):
        await edits.get("malformed", 100, now=NOW)
    expiry = NOW + timedelta(hours=1)
    with pytest.raises(PeriodEditUnavailable):
        await edits.get(form.id, 100, now=expiry)
    context = await edits.inputs.current(100, now=NOW)
    foreign = replace(context, feature=METADATA)
    with pytest.raises(PeriodEditUnavailable):
        await edits.capture(foreign, "30", 2, now=NOW)
    with pytest.raises(PeriodEditUnavailable):
        await edits.select(form.id, 100, form.revision, 2, PeriodField.RESET_DAYS, now=NOW)


async def test_missing_or_live_offer_is_unavailable_and_unknown_period_does_not_start_input(editor):
    edits, drafts, origin = editor
    with pytest.raises(CatalogUnavailable):
        await edits.begin(origin, "missing", 1, 1, now=NOW)
    with pytest.raises(CatalogUnavailable):
        await edits.begin(origin, "example", 1, 1, period_key="missing", now=NOW)
    async with drafts.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET state='published' WHERE key='example'")
    with pytest.raises(CatalogUnavailable):
        await edits.begin(origin, "example", 1, 1, now=NOW)
    assert await edits.inputs.current(100, now=NOW) is None


async def test_schema_rejects_a_saved_receipt_without_its_accepted_revision(editor):
    edits, drafts, origin = editor
    form = await edits.begin(origin, "example", 1, 1, now=NOW)
    async with drafts.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute(
                "UPDATE catalog_period_forms SET phase='saved' WHERE id=?", (form.id,)
            )
    assert (await edits.get(form.id, 100, now=NOW)).phase == "editing"


async def test_menu_exit_cancels_only_the_unsaved_period_form(editor):
    edits, drafts, origin = editor
    form = await configured(edits, origin)
    metadata = CatalogEdits(edits.inputs)
    newer = await metadata.begin(origin, EditField.NEW, 7, now=NOW)
    context = await edits.inputs.current(100, now=NOW)
    with pytest.raises(PeriodEditUnavailable):
        await edits.save(form.id, 100, form.revision, 8, now=NOW)
    assert (await edits.inputs.current(100, now=NOW)).reference == newer.id
    assert await edits.inputs.current(100, now=NOW) == context
    assert (await drafts.get("example")).periods == ()


async def test_saved_receipt_does_not_recreate_a_later_removed_unused_period(editor):
    edits, drafts, origin = editor
    form = await configured(edits, origin)
    await edits.save(form.id, 100, form.revision, 7, now=NOW)
    async with drafts.database.transaction() as connection:
        await connection.execute(
            "DELETE FROM catalog_periods WHERE offer_key=? AND key=?", ("example", form.period_key)
        )
    assert await edits.save(form.id, 100, form.revision, 8, now=NOW) == form.period_key
    assert (await drafts.get("example")).periods == ()
