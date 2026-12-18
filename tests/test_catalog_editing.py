"""One-shot metadata forms use real source binding, input ordering and catalog transactions."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.catalog.editing.interaction import FEATURE, CatalogEdits
from sui_bot.catalog.editing.models import EditField, EditPhase, EditUnavailable
from sui_bot.catalog.editing.store import cancel_context
from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable, OfferMetadata
from sui_bot.content.models import Entity, RichText
from sui_bot.interaction.models import InputUnavailable, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.support.catalog_ledger import CatalogDrafts
from tests.test_catalog_drafts import NOW


async def source(database, actor=100, *, route="admin.catalog.directory"):
    navigation = NavigationRepository(database)
    prepared = await navigation.create(
        actor,
        actor,
        ViewState(route=route, actions={"new": {}}),
        now=NOW,
        requires_admin=True,
        administrator=True,
    )
    await navigation.bind(prepared.token, actor, actor, 10, now=NOW, administrator=True)
    return await navigation.origin(prepared.token, actor, actor, now=NOW, administrator=True)


@pytest.fixture
async def editor(tmp_path):
    database = Database(tmp_path / "catalog-editing.sqlite")
    await migrate(database)
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    return CatalogEdits(inputs), CatalogDrafts(database), await source(database)


async def preview(edits, origin, *, field=EditField.NEW, key=None, revision=None, text=None):
    await edits.begin(origin, field, 1, offer_key=key, expected_revision=revision, now=NOW)
    current = await edits.inputs.current(origin.actor_id, now=NOW)
    accepted = await edits.capture(
        current, text if text is not None else RichText("Synthetic draft"), 2, now=NOW
    )
    assert not accepted.invalid
    return accepted.form


async def test_title_capture_is_unpublished_until_one_shot_save_and_survives_reconstruction(editor):
    edits, drafts, origin = editor
    form = await preview(edits, origin)
    key = "plan_" + form.id
    with pytest.raises(CatalogUnavailable):
        await drafts.get(key)
    assert form.phase == EditPhase.PREVIEW
    assert not (await edits.inputs.current(100, now=NOW)).awaiting
    restored = CatalogEdits(edits.inputs)
    assert await restored.save(form.id, 100, form.revision, 3, now=NOW) == key
    assert await edits.inputs.current(100, now=NOW) is None
    assert (await drafts.get(key)).metadata.title == "Synthetic draft"
    assert (await edits.get(form.id, 100, now=NOW)).phase == EditPhase.SAVED
    assert await restored.save(form.id, 100, form.revision, 3, now=NOW) == key
    assert (await drafts.get(key)).revision == 1


async def test_invalid_input_keeps_the_prompt_and_allows_the_next_valid_update(editor):
    edits, _, origin = editor
    form = await edits.begin(origin, EditField.NEW, 1, now=NOW)
    current = await edits.inputs.current(100, now=NOW)
    invalid = await edits.capture(current, None, 2, now=NOW)
    assert invalid.invalid
    assert (await edits.get(form.id, 100, now=NOW)).revision == 1
    assert (await edits.inputs.current(100, now=NOW)).awaiting
    fresh = await edits.inputs.current(100, now=NOW)
    accepted = await edits.capture(fresh, RichText("Valid title"), 3, now=NOW)
    assert accepted.form.phase == EditPhase.PREVIEW


async def test_description_keeps_entities_and_title_edits_do_not_overwrite_it(editor):
    edits, drafts, origin = editor
    await drafts.create("synthetic", OfferMetadata(title="Original"), now=NOW)
    body = RichText("👩‍💻 Full description", (Entity("bold", 6, 16),))
    form = await preview(
        edits, origin, field=EditField.DESCRIPTION, key="synthetic", revision=1, text=body
    )
    await edits.save(form.id, 100, form.revision, 3, now=NOW)
    assert (await drafts.get("synthetic")).metadata.description == body
    title = await edits.begin(
        origin, EditField.TITLE, 4, offer_key="synthetic", expected_revision=2, now=NOW
    )
    current = await edits.inputs.current(100, now=NOW)
    captured = await edits.capture(current, RichText("Renamed"), 5, now=NOW)
    await edits.save(title.id, 100, captured.form.revision, 6, now=NOW)
    assert (await drafts.get("synthetic")).metadata.description == body
    assert (await drafts.get("synthetic")).metadata.title == "Renamed"


async def test_concurrent_save_returns_the_same_committed_receipt(editor):
    edits, drafts, origin = editor
    form = await preview(edits, origin)
    results = await asyncio.gather(
        *(edits.save(form.id, 100, form.revision, 3, now=NOW) for _ in range(2))
    )
    assert results == ["plan_" + form.id] * 2
    assert (await drafts.get(results[0])).revision == 1
    assert await edits.inputs.current(100, now=NOW) is None


async def test_saved_replay_preserves_newer_input_but_advances_its_update_barrier(editor):
    edits, _, origin = editor
    form = await preview(edits, origin)
    key = await edits.save(form.id, 100, form.revision, 3, now=NOW)
    newer = await edits.begin(origin, EditField.NEW, 4, now=NOW)
    current = await edits.inputs.current(100, now=NOW)
    assert await edits.save(form.id, 100, form.revision, 6, now=NOW) == key
    assert (await edits.inputs.current(100, now=NOW)).id == current.id
    with pytest.raises(InputUnavailable):
        await edits.capture(current, RichText("Late answer"), 5, now=NOW)
    accepted = await edits.capture(current, RichText("Current answer"), 7, now=NOW)
    assert accepted.form.id == newer.id


async def test_cancel_does_not_create_an_offer_and_saved_cancel_cannot_end_new_input(editor):
    edits, drafts, origin = editor
    form = await preview(edits, origin)
    await edits.cancel(form.id, 100, form.revision, 3, now=NOW)
    with pytest.raises(CatalogUnavailable):
        await drafts.get("plan_" + form.id)
    with pytest.raises(EditUnavailable):
        await edits.get(form.id, 100, now=NOW)
    fresh = await edits.begin(origin, EditField.NEW, 4, now=NOW)
    current = await edits.inputs.current(100, now=NOW)
    accepted = await edits.capture(current, RichText("Saved"), 5, now=NOW)
    await edits.save(fresh.id, 100, accepted.form.revision, 6, now=NOW)
    await edits.begin(origin, EditField.NEW, 7, now=NOW)
    newer = await edits.inputs.current(100, now=NOW)
    await edits.cancel(fresh.id, 100, accepted.form.revision, 8, now=NOW)
    assert await edits.inputs.current(100, now=NOW) == newer


async def test_failure_after_catalog_write_rolls_back_both_save_and_input_completion(editor):
    edits, drafts, origin = editor
    form = await preview(edits, origin)
    async with drafts.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_saved BEFORE UPDATE ON catalog_edit_forms "
            "WHEN NEW.phase='saved' BEGIN SELECT RAISE(ABORT,'Synthetic failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError):
        await edits.save(form.id, 100, form.revision, 3, now=NOW)
    with pytest.raises(CatalogUnavailable):
        await drafts.get("plan_" + form.id)
    assert (await edits.get(form.id, 100, now=NOW)).phase == EditPhase.PREVIEW
    assert await edits.inputs.current(100, now=NOW) is not None
    async with drafts.database.transaction() as connection:
        await connection.execute("DROP TRIGGER reject_saved")
    assert await edits.save(form.id, 100, form.revision, 4, now=NOW) == "plan_" + form.id


async def test_conflicting_admin_edit_preserves_the_unpublished_value(editor):
    edits, drafts, origin = editor
    await drafts.create("synthetic", OfferMetadata(title="Original"), now=NOW)
    form = await preview(edits, origin, field=EditField.TITLE, key="synthetic", revision=1)
    await drafts.edit_metadata(
        "synthetic", OfferMetadata(title="Other admin"), expected_revision=1, now=NOW
    )
    with pytest.raises(CatalogConflict):
        await edits.save(form.id, 100, form.revision, 3, now=NOW)
    assert (await drafts.get("synthetic")).metadata.title == "Other admin"
    assert (await edits.get(form.id, 100, now=NOW)).value.text == "Synthetic draft"
    assert await edits.inputs.current(100, now=NOW) is not None


async def test_stale_source_cannot_cancel_another_feature_input(editor):
    edits, drafts, origin = editor
    edits.inputs.register("example.other")

    async def begin(_connection):
        return Target("other-source", True, NOW + timedelta(hours=1), None)

    previous, _ = await edits.inputs.begin(100, "example.other", 1, begin, now=NOW)
    await source(drafts.database)
    with pytest.raises(NavigationUnavailable):
        await edits.begin(origin, EditField.NEW, 2, now=NOW)
    assert await edits.inputs.current(100, now=NOW) == previous


async def test_wrong_owner_foreign_feature_and_expiry_cannot_save_a_form(editor):
    edits, _, origin = editor
    form = await edits.begin(origin, EditField.NEW, 1, now=NOW)
    current = await edits.inputs.current(100, now=NOW)
    foreign = replace(current, feature="example.other")
    with pytest.raises(EditUnavailable):
        await edits.capture(foreign, RichText("Foreign"), 2, now=NOW)
    with pytest.raises(EditUnavailable):
        await edits.get(form.id, 200, now=NOW)
    expired = NOW + timedelta(hours=2)
    with pytest.raises(EditUnavailable):
        await edits.get(form.id, 100, now=expired)


async def test_edit_again_invalidates_the_old_preview_and_empty_description_is_explicit(editor):
    edits, drafts, origin = editor
    form = await preview(edits, origin)
    await edits.input_again(form.id, 100, form.revision, 3, now=NOW)
    with pytest.raises(EditUnavailable):
        await edits.save(form.id, 100, form.revision, 4, now=NOW)
    current = await edits.inputs.current(100, now=NOW)
    captured = await edits.capture(current, RichText("Changed"), 5, now=NOW)
    key = await edits.save(form.id, 100, captured.form.revision, 6, now=NOW)
    assert (await drafts.get(key)).metadata.title == "Changed"
    description = await edits.begin(
        origin, EditField.DESCRIPTION, 7, offer_key=key, expected_revision=1, now=NOW
    )
    empty = await edits.empty(description.id, 100, description.revision, 8, now=NOW)
    await edits.save(empty.id, 100, empty.revision, 9, now=NOW)
    assert (await drafts.get(key)).metadata.description == RichText("")
