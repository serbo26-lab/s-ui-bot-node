"""Declared SQL templates use native previews and one atomic publication receipt."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.content.editing.interaction import FEATURE, TextEdits
from sui_bot.content.editing.models import TextEditUnavailable
from sui_bot.content.editing.store import cancel_context
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentConflict, ContentRepository
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source


@pytest.fixture
async def editor(tmp_path):
    database = Database(tmp_path / "text-editing.sqlite")
    await migrate(database)
    content = ContentRepository(database)
    await content.seed({"welcome": RichText("Existing welcome"), "menu.admin": RichText("Admin")})
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    return TextEdits(inputs), content, await source(database, route="admin.texts.slot")


async def preview(editor, value=None):
    edits, content, origin = editor
    original = await content.snapshot("welcome")
    await edits.begin(origin, "welcome", 1, expected_revision=original.revision, now=NOW)
    context = await edits.inputs.current(100, now=NOW)
    value = value if value is not None else RichText("Hello {bot_name}", (Entity("bold", 6, 10),))
    captured = await edits.capture(context, value, 2, now=NOW)
    assert not captured.invalid
    return captured.form


async def test_native_preview_is_not_published_until_confirmed_and_saved_replay_is_one_shot(editor):
    edits, content, _ = editor
    form = await preview(editor)
    assert await content.get("welcome") == RichText("Existing welcome")
    assert form.phase == "preview"
    assert form.base_revision == 1
    assert not (await edits.inputs.current(100, now=NOW)).awaiting
    restored = TextEdits(edits.inputs)
    assert (await restored.get(form.id, 100, now=NOW)).value == form.value
    assert await restored.save(form.id, 100, form.revision, 3, now=NOW) == "welcome"
    saved = await content.snapshot("welcome")
    assert saved.revision == 2
    assert saved.value == form.value
    assert await edits.inputs.current(100, now=NOW) is None
    assert await restored.save(form.id, 100, form.revision, 3, now=NOW) == "welcome"
    assert await content.snapshot("welcome") == saved
    assert "Hello" not in repr(form)


@pytest.mark.parametrize(
    "value",
    [
        None,
        RichText("Unknown {locations}"),
        RichText("{bot_name}", (Entity("italic", 0, 3),)),
        RichText("😀" * 16385),
    ],
    ids=["missing", "undeclared", "split-variable", "oversized"],
)
async def test_invalid_input_retains_the_original_prompt_and_content(editor, value):
    edits, content, origin = editor
    await edits.begin(origin, "welcome", 1, expected_revision=1, now=NOW)
    before = await edits.inputs.current(100, now=NOW)
    captured = await edits.capture(before, value, 2, now=NOW)
    assert captured.invalid
    assert captured.form is None
    assert (await edits.inputs.current(100, now=NOW)).id == before.id
    assert (await edits.inputs.current(100, now=NOW)).awaiting
    assert await content.get("welcome") == RichText("Existing welcome")
    valid = await edits.capture(
        await edits.inputs.current(100, now=NOW), RichText("Literal text is also valid"), 3, now=NOW
    )
    assert not valid.invalid


@pytest.mark.parametrize("key", ["menu.admin", "not-registered", "welcome' OR 1=1--"])
async def test_only_declared_information_slots_are_editable(editor, key):
    edits, content, origin = editor
    with pytest.raises(TextEditUnavailable):
        await edits.begin(origin, key, 1, expected_revision=1, now=NOW)
    assert await edits.inputs.current(100, now=NOW) is None
    assert await content.get("menu.admin") == RichText("Admin")


async def test_old_undeclared_template_is_preserved_and_can_be_repaired(editor):
    edits, content, origin = editor
    legacy = RichText("Preserved {support}", (Entity("bold", 0, 9),))
    await content.update("welcome", legacy, 1)
    form = await edits.begin(origin, "welcome", 1, expected_revision=2, now=NOW)
    assert form.value == legacy
    assert await content.get("welcome") == legacy
    context = await edits.inputs.current(100, now=NOW)
    captured = await edits.capture(context, RichText("Hello {bot_name}"), 2, now=NOW)
    await edits.save(form.id, 100, captured.form.revision, 3, now=NOW)
    assert (await content.snapshot("welcome")).revision == 3


async def test_edit_again_and_explicit_empty_do_not_reseed_the_welcome(editor):
    edits, content, _ = editor
    form = await preview(editor)
    form = await edits.input_again(form.id, 100, form.revision, 3, now=NOW)
    assert form.phase == "input"
    assert (await edits.inputs.current(100, now=NOW)).awaiting
    with pytest.raises(TextEditUnavailable):
        await edits.save(form.id, 100, form.revision, 4, now=NOW)
    form = await edits.empty(form.id, 100, form.revision, 4, now=NOW)
    assert form.phase == "preview"
    assert form.value == RichText("")
    await edits.save(form.id, 100, form.revision, 5, now=NOW)
    await content.seed({"welcome": RichText("A later package default")})
    assert await content.get("welcome") == RichText("")


@pytest.mark.parametrize("deleted", [False, True])
async def test_concurrent_content_write_or_tombstone_is_not_overwritten(editor, deleted):
    edits, content, _ = editor
    form = await preview(editor)
    if deleted:
        await content.delete("welcome", 1)
    else:
        await content.update("welcome", RichText("Concurrent text"), 1)
    with pytest.raises(ContentConflict):
        await edits.save(form.id, 100, form.revision, 3, now=NOW)
    assert (await edits.get(form.id, 100, now=NOW)).value == form.value
    assert await edits.inputs.current(100, now=NOW) is not None
    if deleted:
        with pytest.raises(KeyError):
            await content.get("welcome")
    else:
        assert await content.get("welcome") == RichText("Concurrent text")


async def test_parallel_confirmations_commit_one_content_revision(editor):
    edits, content, _ = editor
    form = await preview(editor)
    results = await asyncio.gather(
        edits.save(form.id, 100, form.revision, 3, now=NOW),
        TextEdits(edits.inputs).save(form.id, 100, form.revision, 4, now=NOW),
    )
    assert results == ["welcome", "welcome"]
    assert (await content.snapshot("welcome")).revision == 2


async def test_receipt_write_failure_rolls_back_content_and_input_completion(editor):
    edits, content, _ = editor
    form = await preview(editor)
    before = await edits.inputs.current(100, now=NOW)
    async with edits.inputs.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_text_receipt BEFORE UPDATE ON content_edit_forms "
            "WHEN NEW.phase='saved' BEGIN SELECT RAISE(ABORT,'Synthetic receipt failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError, match="Synthetic receipt failure"):
        await edits.save(form.id, 100, form.revision, 3, now=NOW)
    assert await content.get("welcome") == RichText("Existing welcome")
    assert (await content.snapshot("welcome")).revision == 1
    assert await edits.inputs.current(100, now=NOW) == before
    assert (await edits.get(form.id, 100, now=NOW)).phase == "preview"
    async with edits.inputs.database.transaction() as connection:
        await connection.execute("DROP TRIGGER reject_text_receipt")
    await edits.save(form.id, 100, form.revision, 3, now=NOW)
    assert (await content.snapshot("welcome")).revision == 2


async def test_saved_replay_and_cancel_preserve_a_newer_input_and_advance_its_barrier(editor):
    edits, content, origin = editor
    saved = await preview(editor)
    await edits.save(saved.id, 100, saved.revision, 3, now=NOW)
    newer = await edits.begin(origin, "welcome", 4, expected_revision=2, now=NOW)
    context = await edits.inputs.current(100, now=NOW)
    await edits.save(saved.id, 100, saved.revision, 7, now=NOW)
    await edits.cancel(saved.id, 100, saved.revision, 8, now=NOW)
    assert (await edits.inputs.current(100, now=NOW)).id == context.id
    assert (await edits.get(newer.id, 100, now=NOW)).phase == "input"
    earlier = RichText("Earlier answer")
    with pytest.raises(InputUnavailable):
        await edits.capture(context, earlier, 6, now=NOW)
    assert (await content.snapshot("welcome")).revision == 2


async def test_wrong_owner_revision_or_non_admin_origin_cannot_change_text(editor):
    edits, content, origin = editor
    form = await preview(editor)
    with pytest.raises(TextEditUnavailable):
        await edits.save(form.id, 101, form.revision, 3, now=NOW)
    with pytest.raises(TextEditUnavailable):
        await edits.save(form.id, 100, form.revision + 1, 3, now=NOW)
    forged = replace(origin, requires_admin=False)
    with pytest.raises(NavigationUnavailable):
        await edits.begin(forged, "welcome", 3, expected_revision=1, now=NOW)
    assert await content.get("welcome") == RichText("Existing welcome")


async def test_unsaved_expiry_and_cancel_never_publish_the_staged_template(editor):
    edits, content, _ = editor
    form = await preview(editor)
    expired = NOW + timedelta(hours=2)
    with pytest.raises(TextEditUnavailable):
        await edits.get(form.id, 100, now=expired)
    await edits.cancel(form.id, 100, form.revision, 3, now=NOW)
    with pytest.raises(TextEditUnavailable):
        await edits.save(form.id, 100, form.revision, 4, now=NOW)
    assert await content.get("welcome") == RichText("Existing welcome")


async def test_absent_or_deleted_slot_cannot_begin_and_does_not_cancel_other_input(editor):
    edits, content, origin = editor
    current = await edits.begin(origin, "welcome", 1, expected_revision=1, now=NOW)
    before = await edits.inputs.current(100, now=NOW)
    await content.delete("welcome", 1)
    with pytest.raises(TextEditUnavailable):
        await edits.begin(origin, "welcome", 2, expected_revision=1, now=NOW)
    assert await edits.inputs.current(100, now=NOW) == before
    assert (await edits.get(current.id, 100, now=NOW)).phase == "input"


async def test_saved_receipt_is_available_after_form_expiry(editor):
    edits, content, _ = editor
    form = await preview(editor)
    await edits.save(form.id, 100, form.revision, 3, now=NOW)
    assert (
        await edits.save(form.id, 100, form.revision, 4, now=NOW + timedelta(days=2)) == "welcome"
    )
    assert (await content.snapshot("welcome")).revision == 2


@pytest.mark.parametrize("case", ["unknown", "wrong_message", "expired"])
async def test_actual_source_binding_is_checked_before_replacing_existing_input(editor, case):
    edits, content, origin = editor
    await edits.begin(origin, "welcome", 1, expected_revision=1, now=NOW)
    before = await edits.inputs.current(100, now=NOW)
    selected = {
        "unknown": replace(origin, token="x" * 24),
        "wrong_message": replace(origin, message_id=11),
        "expired": origin,
    }[case]
    now = NOW + timedelta(days=8) if case == "expired" else NOW
    with pytest.raises(NavigationUnavailable):
        await edits.begin(selected, "welcome", 2, expected_revision=1, now=now)
    assert await edits.inputs.current(100, now=NOW) == before
    assert await content.get("welcome") == RichText("Existing welcome")


async def test_forged_administrative_flag_cannot_upgrade_a_stored_public_source(editor):
    edits, _, _ = editor
    navigation = NavigationRepository(edits.inputs.database)
    ordinary = await navigation.create(
        100, 100, ViewState(route="menu", actions={"edit": {}}), now=NOW
    )
    await navigation.bind(ordinary.token, 100, 100, 10, now=NOW)
    ordinary = await navigation.origin(ordinary.token, 100, 100, now=NOW)
    forged = replace(ordinary, requires_admin=True)
    with pytest.raises(NavigationUnavailable):
        await edits.begin(forged, "welcome", 1, expected_revision=1, now=NOW)


async def test_stale_card_cannot_begin_by_silently_adopting_a_new_content_revision(editor):
    edits, content, origin = editor
    await edits.begin(origin, "welcome", 1, expected_revision=1, now=NOW)
    previous = await edits.inputs.current(100, now=NOW)
    await content.update("welcome", RichText("Another administrator's text"), 1)
    with pytest.raises(ContentConflict):
        await edits.begin(origin, "welcome", 2, expected_revision=1, now=NOW)
    assert await edits.inputs.current(100, now=NOW) == previous
    assert await content.get("welcome") == RichText("Another administrator's text")
