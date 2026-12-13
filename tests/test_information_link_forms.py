"""Real SQLite verifies confirmed link commands, concurrent saves and shared input ownership."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import aiosqlite
import pytest
from pydantic import ValidationError

from sui_bot.content.models import RichText
from sui_bot.information.editing.interaction import FEATURE, LinkEdits
from sui_bot.information.editing.models import LinkEditUnavailable, LinkRequest
from sui_bot.information.editing.store import cancel_context
from sui_bot.information.models import InformationConflict, InformationUnavailable, LinkValue
from sui_bot.information.repository import InformationRepository
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source


@pytest.fixture
async def editor(tmp_path):
    database = Database(tmp_path / "link-forms.sqlite")
    await migrate(database)
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    return LinkEdits(inputs), InformationRepository(database), await source(database)


async def capture(edits, text, update, *, actor=100):
    context = await edits.inputs.current(actor, now=NOW)
    value = RichText(text) if text is not None else None
    result = await edits.capture(context, value, update, now=NOW)
    return result


async def preview(editor, *, actor=100, update=1, revision=1):
    edits, repository, origin = editor
    if actor != 100:
        origin = await source(repository.database, actor=actor)
    request = LinkRequest(action="create", revision=revision)
    await edits.begin(origin, request, update, now=NOW)
    assert not (await capture(edits, "Document", update + 1, actor=actor)).invalid
    captured = await capture(
        edits, "https://documents.example.test/document", update + 2, actor=actor
    )
    return captured.form


async def test_two_real_inputs_preview_without_publication_and_concurrent_save_is_one_link(editor):
    edits, repository, _ = editor
    form = await preview(editor)
    assert form.phase == "preview"
    assert not (await repository.get()).links
    assert not (await edits.inputs.current(100, now=NOW)).awaiting
    restored = LinkEdits(edits.inputs)
    assert await restored.get(form.id, 100, now=NOW) == form
    results = await asyncio.gather(
        *(restored.save(form.id, 100, form.revision, 4, now=NOW) for _ in range(2))
    )
    current = await repository.get()
    assert len(current.links) == 1
    assert results == [current.links[0].id] * 2
    assert current.links[0].value == form.value
    assert current.revision == 2
    assert await edits.inputs.current(100, now=NOW) is None
    assert "documents.example.test" not in repr(form)


@pytest.mark.parametrize("value", [None, " ", "Line\nbreak", "😀" * 33])
async def test_invalid_label_retains_input_without_a_fabricated_destination(editor, value):
    edits, repository, origin = editor
    await edits.begin(origin, LinkRequest(action="create", revision=1), 1, now=NOW)
    result = await capture(edits, value, 2)
    assert result.invalid
    current = await edits.inputs.current(100, now=NOW)
    form = await edits.get(current.reference, 100, now=NOW)
    assert form.phase == "label"
    assert form.label is None
    assert form.url is None
    assert current.awaiting
    assert not (await repository.get()).links


@pytest.mark.parametrize(
    "value",
    [
        None,
        "javascript:alert(1)",
        "https://login:password@documents.example.test/",
        "https://documents.example.test/ two",
        "https://documents.example.test/" + "😀" * 1024,
    ],
)
async def test_invalid_url_retains_real_label_and_url_prompt(editor, value):
    edits, repository, origin = editor
    await edits.begin(origin, LinkRequest(action="create", revision=1), 1, now=NOW)
    accepted = await capture(edits, "Real label", 2)
    assert accepted.form.phase == "url"
    assert accepted.form.url is None
    assert (await capture(edits, value, 3)).invalid
    current = await edits.inputs.current(100, now=NOW)
    form = await edits.get(current.reference, 100, now=NOW)
    assert current.awaiting
    assert form.label == "Real label"
    assert form.url is None
    assert not (await repository.get()).links


@pytest.mark.parametrize("action", ["label", "url", "visibility", "remove", "up", "down"])
async def test_existing_link_commands_keep_identity_and_wait_for_confirmation(editor, action):
    edits, repository, origin = editor
    first = await repository.add(
        LinkValue(label="First", url="https://documents.example.test/first"), expected_revision=1
    )
    second = await repository.add(
        LinkValue(label="Second", url="https://documents.example.test/second"), expected_revision=2
    )
    identifier = second if action == "up" else first
    request = LinkRequest(action=action, revision=3, target=identifier)
    form = await edits.begin(origin, request, 1, now=NOW)
    before = await repository.get()
    if action in {"label", "url"}:
        value = "Changed label" if action == "label" else "https://documents.example.test/changed"
        form = (await capture(edits, value, 2)).form
    else:
        assert form.phase == "preview"
        assert not (await edits.inputs.current(100, now=NOW)).awaiting
        context = await edits.inputs.current(100, now=NOW)
        unrelated = RichText("Must not change")
        with pytest.raises(InputUnavailable):
            await edits.capture(context, unrelated, 2, now=NOW)
    assert await repository.get() == before
    assert await edits.save(form.id, 100, form.revision, 3, now=NOW) == identifier
    current = await repository.get()
    assert current.revision == before.revision + 1
    if action == "remove":
        assert [item.id for item in current.links] == [second]
    elif action in {"up", "down"}:
        assert [item.id for item in current.links] == [second, first]
    else:
        selected = next(item for item in current.links if item.id == identifier)
        if action == "label":
            assert selected.value.label == "Changed label"
        elif action == "url":
            assert selected.value.url == "https://documents.example.test/changed"
        else:
            assert not selected.value.enabled


async def test_another_admin_save_conflicts_without_overwriting_or_losing_preview(editor):
    edits, repository, _ = editor
    first = await preview(editor)
    second = await preview(editor, actor=200)
    await edits.save(second.id, 200, second.revision, 4, now=NOW)
    with pytest.raises(InformationConflict):
        await edits.save(first.id, 100, first.revision, 4, now=NOW)
    assert len((await repository.get()).links) == 1
    assert await edits.get(first.id, 100, now=NOW) == first
    assert (await edits.inputs.current(100, now=NOW)).reference == first.id


async def test_saved_replay_and_cancel_preserve_a_newer_input(editor):
    edits, repository, origin = editor
    form = await preview(editor)
    saved = await edits.save(form.id, 100, form.revision, 4, now=NOW)
    newer = await edits.begin(origin, LinkRequest(action="create", revision=2), 5, now=NOW)
    before = await edits.inputs.current(100, now=NOW)
    assert await edits.save(form.id, 100, form.revision, 6, now=NOW) == saved
    await edits.cancel(form.id, 100, form.revision, 7, now=NOW)
    assert (await edits.inputs.current(100, now=NOW)).reference == newer.id
    assert (await edits.inputs.current(100, now=NOW)).id == before.id
    assert len((await repository.get()).links) == 1


async def test_receipt_write_failure_rolls_back_link_revision_and_input_completion(editor):
    edits, repository, _ = editor
    form = await preview(editor)
    before = await edits.inputs.current(100, now=NOW)
    async with repository.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_receipt BEFORE UPDATE ON information_link_forms "
            "WHEN NEW.phase='saved' BEGIN "
            "SELECT RAISE(FAIL,'Synthetic receipt failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError):
        await edits.save(form.id, 100, form.revision, 4, now=NOW)
    assert not (await repository.get()).links
    assert (await repository.get()).revision == 1
    assert await edits.inputs.current(100, now=NOW) == before
    assert await edits.get(form.id, 100, now=NOW) == form


async def test_input_again_requires_both_create_fields_again_and_cannot_save_partial_input(editor):
    edits, repository, _ = editor
    form = await preview(editor)
    form = await edits.input_again(form.id, 100, form.revision, 4, now=NOW)
    assert form.phase == "label"
    form = (await capture(edits, "New label", 5)).form
    assert form.phase == "url"
    with pytest.raises(LinkEditUnavailable):
        await edits.save(form.id, 100, form.revision, 6, now=NOW)
    assert not (await repository.get()).links
    form = (await capture(edits, "https://documents.example.test/new", 7)).form
    await edits.save(form.id, 100, form.revision, 8, now=NOW)
    assert (await repository.get()).links[0].value.label == "New label"


async def test_stale_begin_rolls_back_replacing_an_existing_input(editor):
    edits, repository, origin = editor
    await edits.begin(origin, LinkRequest(action="create", revision=1), 1, now=NOW)
    before = await edits.inputs.current(100, now=NOW)
    await repository.add(
        LinkValue(label="Other", url="https://documents.example.test/other"), expected_revision=1
    )
    stale = LinkRequest(action="create", revision=1)
    with pytest.raises(InformationConflict):
        await edits.begin(origin, stale, 2, now=NOW)
    assert await edits.inputs.current(100, now=NOW) == before


async def test_missing_target_and_boundary_move_do_not_replace_input(editor):
    edits, repository, origin = editor
    existing = await edits.begin(origin, LinkRequest(action="create", revision=1), 1, now=NOW)
    missing = LinkRequest(action="remove", revision=1, target="a" * 32)
    with pytest.raises(InformationUnavailable):
        await edits.begin(origin, missing, 2, now=NOW)
    assert (await edits.inputs.current(100, now=NOW)).reference == existing.id
    first = await repository.add(
        LinkValue(label="First", url="https://documents.example.test/first"), expected_revision=1
    )
    boundary = LinkRequest(action="up", revision=2, target=first)
    with pytest.raises(InformationUnavailable):
        await edits.begin(origin, boundary, 3, now=NOW)
    assert (await edits.inputs.current(100, now=NOW)).reference == existing.id


@pytest.mark.parametrize("case", ["unbound", "public", "forged", "expired"])
async def test_source_must_be_actual_current_administrative_binding(editor, case):
    edits, repository, origin = editor
    if case == "unbound":
        origin = replace(origin, message_id=999)
    elif case == "public":
        origin = replace(origin, requires_admin=False)
    elif case == "forged":
        public = await source(repository.database)
        async with repository.database.transaction() as connection:
            await connection.execute(
                "UPDATE navigation_views SET requires_admin=0 WHERE token=?", (public.token,)
            )
        origin = replace(public, requires_admin=True)
    now = NOW + timedelta(days=8) if case == "expired" else NOW
    request = LinkRequest(action="create", revision=1)
    with pytest.raises(NavigationUnavailable):
        await edits.begin(origin, request, 1, now=now)
    assert await edits.inputs.current(100, now=NOW) is None


async def test_expired_preview_and_other_actor_cannot_apply(editor):
    edits, repository, _ = editor
    form = await preview(editor)
    with pytest.raises(LinkEditUnavailable):
        await edits.get(form.id, 200, now=NOW)
    later = NOW + timedelta(minutes=61)
    with pytest.raises(LinkEditUnavailable):
        await edits.save(form.id, 100, form.revision, 4, now=later)
    assert not (await repository.get()).links


@pytest.mark.parametrize(
    "values",
    [
        {"action": "create", "target": "a" * 32},
        {"action": "remove"},
        {"action": "unknown"},
        {"action": "create", "revision": True},
    ],
)
def test_invalid_command_shape_is_rejected(values):
    supplied = {"revision": 1, **values}
    with pytest.raises(ValidationError):
        LinkRequest.model_validate(supplied)


@pytest.mark.parametrize("phase", ["label", "url", "preview"])
async def test_cancellation_keeps_published_collection_unchanged(editor, phase):
    edits, repository, origin = editor
    form = await edits.begin(origin, LinkRequest(action="create", revision=1), 1, now=NOW)
    update = 2
    if phase in {"url", "preview"}:
        form = (await capture(edits, "Document", update)).form
        update += 1
    if phase == "preview":
        form = (await capture(edits, "https://documents.example.test/document", update)).form
        update += 1
    await edits.cancel(form.id, 100, form.revision, update, now=NOW)
    assert await edits.inputs.current(100, now=NOW) is None
    assert not (await repository.get()).links
    assert (await repository.get()).revision == 1


async def test_full_collection_rejects_new_form_without_discarding_older_input(editor):
    edits, repository, origin = editor
    original = await edits.begin(origin, LinkRequest(action="create", revision=1), 1, now=NOW)
    value = LinkValue(label="Document", url="https://documents.example.test/document")
    for index in range(32):
        await repository.add(value, expected_revision=index + 1)
    request = LinkRequest(action="create", revision=33)
    with pytest.raises(InformationUnavailable):
        await edits.begin(origin, request, 2, now=NOW)
    assert (await edits.inputs.current(100, now=NOW)).reference == original.id
