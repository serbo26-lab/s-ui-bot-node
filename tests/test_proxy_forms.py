"""Real SQLite exercises confirmed commands, ownership and restart-safe replay."""

import asyncio
from datetime import timedelta

import pytest

from sui_bot.content.models import RichText
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.telegram_proxies import form_store
from sui_bot.telegram_proxies.edit_models import EditUnavailable, Request
from sui_bot.telegram_proxies.editing import ProxyEdits
from sui_bot.telegram_proxies.models import Audience, Mode, ProxyConflict, Settings
from sui_bot.telegram_proxies.repository import ProxyCatalog
from sui_bot.telegram_proxies.schema import SCHEMA
from tests.test_catalog_editing import source
from tests.test_proxy_catalog import NOW, value


@pytest.fixture
async def editor(tmp_path):
    database = Database(tmp_path / "proxy-forms.sqlite")
    await migrate(database)
    async with database.transaction() as connection:
        for statement in (*SCHEMA, *form_store.SCHEMA):
            await connection.execute(statement)
    inputs = InputCoordinator(database)
    inputs.register(form_store.FEATURE, form_store.cancel_context)
    administrators = {100, 200}
    return (
        ProxyEdits(inputs, administrators.__contains__),
        ProxyCatalog(database),
        await source(database),
        administrators,
    )


async def capture(edits, text, update, *, actor=100):
    context = await edits.inputs.current(actor, now=NOW)
    return await edits.capture(
        context, RichText(text) if text is not None else None, update, now=NOW
    )


async def added_form(editor):
    edits, catalog, origin, _ = editor
    current = await catalog.read()
    await edits.begin(origin, Request(action="add", revision=current.revision), 1, now=NOW)
    await capture(edits, "Example", 2)
    return (await capture(edits, value().url, 3)).form


async def test_two_inputs_require_confirmation_and_reconstruction_replays_one_insert(editor):
    edits, catalog, _, administrators = editor
    form = await added_form(editor)
    assert form.phase == "preview"
    assert (await catalog.read()).entries == ()
    assert not (await edits.inputs.current(100, now=NOW)).awaiting
    restarted = ProxyEdits(edits.inputs, administrators.__contains__)
    assert await restarted.get(form.id, 100, now=NOW) == form
    results = await asyncio.gather(
        *(restarted.save(form.id, 100, form.revision, 4, now=NOW) for _ in range(2))
    )
    current = await catalog.read()
    assert len(current.entries) == 1
    assert results == [str(current.entries[0].id)] * 2
    assert current.entries[0].value == form.draft.value()
    assert current.revision == 2
    assert await edits.inputs.current(100, now=NOW) is None
    assert "example.test" not in repr(form)


@pytest.mark.parametrize("action", ["title", "url", "enabled", "mode", "remove", "up", "down"])
async def test_entry_command_preserves_identity_and_others_until_save(editor, action):
    edits, catalog, origin, _ = editor
    first = await catalog.add(value("First"), revision=1, now=NOW)
    second = await catalog.add(value("Second"), revision=2, now=NOW)
    target = second if action == "up" else first
    options = {"mode": Mode.PUBLIC} if action == "mode" else {}
    request = Request(action=action, revision=3, target=target, **options)
    form = await edits.begin(origin, request, 1, now=NOW)
    before = await catalog.read()
    if action in {"title", "url"}:
        text = "Renamed" if action == "title" else "https://example.test/changed"
        form = (await capture(edits, text, 2)).form
    assert form.phase == "preview"
    assert await catalog.read() == before
    assert await edits.save(form.id, 100, form.revision, 3, now=NOW) == str(target)
    current = await catalog.read()
    assert current.revision == 4
    if action == "remove":
        assert [row.id for row in current.entries] == [second]
    elif action in {"up", "down"}:
        assert [row.id for row in current.entries] == [second, first]
    else:
        changed = next(row for row in current.entries if row.id == target)
        assert changed.value == form.draft.value()
        assert current.entries[1] == before.entries[1]


@pytest.mark.parametrize("action", ["global_enabled", "global_audience"])
async def test_global_confirmation_changes_no_entry_and_preserves_url(editor, action):
    edits, catalog, origin, _ = editor
    await catalog.add(value(), revision=1, now=NOW)
    options = {"audience": Audience.ACCESS} if action == "global_audience" else {}
    form = await edits.begin(origin, Request(action=action, revision=2, **options), 1, now=NOW)
    before = await catalog.read()
    assert before.settings == Settings(enabled=False)
    assert await edits.save(form.id, 100, 1, 2, now=NOW) == "catalog"
    after = await catalog.read()
    assert after.settings == form.draft.settings()
    assert after.entries == before.entries


@pytest.mark.parametrize(
    "field,text",
    [
        ("title", None),
        ("title", " "),
        ("title", "A\nB"),
        ("url", "javascript:alert(1)"),
        ("url", "https://"),
    ],
)
async def test_invalid_input_never_publishes_or_exits_its_field(editor, field, text):
    edits, catalog, origin, _ = editor
    form = await edits.begin(origin, Request(action="add", revision=1), 1, now=NOW)
    if field == "url":
        form = (await capture(edits, "Valid", 2)).form
    assert (await capture(edits, text, 3)).invalid
    assert await edits.get(form.id, 100, now=NOW) == form
    assert (await edits.inputs.current(100, now=NOW)).awaiting
    assert not (await catalog.read()).entries


async def test_concurrent_other_administrator_change_prevents_stale_publication(editor):
    edits, catalog, _, _ = editor
    form = await added_form(editor)
    await catalog.configure(Settings(enabled=True), revision=1)
    before = await catalog.read()
    with pytest.raises(ProxyConflict):
        await edits.save(form.id, 100, form.revision, 4, now=NOW)
    assert await catalog.read() == before
    assert (await edits.get(form.id, 100, now=NOW)).phase == "preview"


async def test_cancel_replacement_and_stale_updates_cannot_publish(editor):
    edits, catalog, origin, _ = editor
    form = await added_form(editor)
    await edits.input_again(form.id, 100, form.revision, 4, now=NOW)
    with pytest.raises(EditUnavailable):
        await edits.save(form.id, 100, form.revision, 5, now=NOW)
    await edits.begin(origin, Request(action="global_enabled", revision=1), 6, now=NOW)
    with pytest.raises(EditUnavailable):
        await edits.get(form.id, 100, now=NOW)
    current = await edits.inputs.current(100, now=NOW)
    await edits.inputs.cancel(100, 7, now=NOW)
    with pytest.raises(InputUnavailable):
        await edits.capture(current, RichText("Late"), 8, now=NOW)
    assert not (await catalog.read()).entries


async def test_foreign_actor_revoked_administrator_and_expiry_fail_before_write(editor):
    edits, catalog, _, administrators = editor
    form = await added_form(editor)
    with pytest.raises(EditUnavailable):
        await edits.get(form.id, 200, now=NOW)
    administrators.remove(100)
    with pytest.raises(NavigationUnavailable):
        await edits.save(form.id, 100, form.revision, 4, now=NOW)
    administrators.add(100)
    with pytest.raises(EditUnavailable):
        await edits.save(form.id, 100, form.revision, 5, now=NOW + timedelta(hours=2))
    assert not (await catalog.read()).entries
