"""Real bot SQLite exercises durable source drafts, cancellation and confirmed edits."""

import asyncio
from datetime import timedelta

import pytest

from sui_bot.catalog.models import OfferMetadata
from sui_bot.catalog.repository import CatalogDrafts
from sui_bot.external_sources import form_store
from sui_bot.external_sources.edit_models import EditUnavailable, Request
from sui_bot.external_sources.editing import SourceEdits
from sui_bot.external_sources.fetch import FetchProblem, SourceFetchError
from sui_bot.external_sources.models import Assignment, SourceConflict
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.external_sources.schema import SCHEMA
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source
from tests.test_external_source_catalog import input_value
from tests.test_external_source_input import PROXY, VLESS


@pytest.fixture
async def editor(tmp_path):
    database = Database(tmp_path / "source-forms.sqlite")
    await migrate(database)
    async with database.transaction() as connection:
        for statement in (*SCHEMA, *form_store.SCHEMA):
            await connection.execute(statement)
    inputs = InputCoordinator(database)
    inputs.register(form_store.FEATURE, form_store.cancel_context)
    admins = {100, 200}
    edits = SourceEdits(inputs, admins.__contains__, clock=lambda: NOW)
    return edits, SourceCatalog(database), await source(database), admins


async def capture(edits, value, update):
    return await edits.capture(await edits.inputs.current(100, now=NOW), value, update, now=NOW)


async def add_preview(editor, *, raw=VLESS):
    edits, catalog, origin, _ = editor
    form = await edits.begin(
        origin, Request(action="add", revision=(await catalog.read()).revision), 1, now=NOW
    )
    assert form.phase == "delivery"
    form = await edits.choose(form.id, 100, form.revision, 2, "links", now=NOW)
    assert form.phase == "name"
    await capture(edits, "Example", 3)
    return (await capture(edits, raw, 4)).form


async def test_complete_source_is_unpublished_until_one_replayable_confirmed_save(editor):
    edits, catalog, _, admins = editor
    form = await add_preview(editor)
    assert form.phase == "preview" and not (await catalog.read()).sources
    assert not (await edits.inputs.current(100, now=NOW)).awaiting
    restarted = SourceEdits(edits.inputs, admins.__contains__, clock=lambda: NOW)
    assert await restarted.get(form.id, 100, now=NOW) == form
    results = await asyncio.gather(
        *(restarted.save(form.id, 100, form.revision, 5, now=NOW) for _ in range(2))
    )
    current = await catalog.read()
    assert results == [str(current.sources[0].id)] * 2
    assert len(current.sources) == 1 and current.sources[0].check_ok
    assert current.sources[0].value.assignment == Assignment()
    assert await edits.inputs.current(100, now=NOW) is None
    assert VLESS not in repr(form)


@pytest.mark.parametrize("action", ["name", "input", "enabled", "remove"])
async def test_existing_source_edits_preserve_identity_and_wait_for_confirmation(editor, action):
    edits, catalog, origin, _ = editor
    identifier = await catalog.add(input_value(), revision=1, now=NOW)
    form = await edits.begin(
        origin, Request(action=action, revision=2, target=identifier), 1, now=NOW
    )
    original = await catalog.get(identifier)
    if action == "name":
        form = (await capture(edits, "Changed", 2)).form
    elif action == "input":
        form = await edits.choose(form.id, 100, form.revision, 2, "links", now=NOW)
        form = (await capture(edits, PROXY, 3)).form
    assert form.phase == "preview" and await catalog.get(identifier) == original
    await edits.save(form.id, 100, form.revision, 4, now=NOW)
    result = await catalog.get(identifier)
    assert result.id == identifier
    if action == "remove":
        assert result.value is None
    else:
        assert result.value.assignment == original.value.assignment
        if action == "enabled":
            assert not result.value.enabled
        elif action == "name":
            assert result.value.name == "Changed"
        else:
            assert result.value.links[0].uri == PROXY and result.check_ok


async def test_tariff_and_trial_choices_are_drafts_and_survive_return_from_review(editor):
    edits, catalog, origin, _ = editor
    await CatalogDrafts(catalog.database).create(
        "sample", OfferMetadata(title="Example tariff"), now=NOW
    )
    identifier = await catalog.add(input_value(), revision=1, now=NOW)
    form = await edits.begin(
        origin, Request(action="assignment", revision=2, target=identifier), 1, now=NOW
    )
    form = await edits.choose(form.id, 100, form.revision, 2, "trial", now=NOW)
    form = await edits.choose(form.id, 100, form.revision, 3, "offer", key="sample", now=NOW)
    assert (await catalog.get(identifier)).value.assignment == Assignment()
    form = await edits.choose(form.id, 100, form.revision, 4, "review", now=NOW)
    form = await edits.input_again(form.id, 100, form.revision, 5, now=NOW)
    assert form.phase == "assignment" and form.draft.value.assignment.trial
    form = await edits.choose(form.id, 100, form.revision, 6, "review", now=NOW)
    await edits.save(form.id, 100, form.revision, 7, now=NOW)
    assert (await catalog.get(identifier)).value.assignment == Assignment(
        trial=True, offer_keys=("sample",)
    )


async def test_invalid_payload_can_be_corrected_and_does_not_clear_existing_source(editor):
    edits, catalog, origin, _ = editor
    identifier = await catalog.add(input_value(), revision=1, now=NOW)
    form = await edits.begin(
        origin, Request(action="input", revision=2, target=identifier), 1, now=NOW
    )
    await edits.choose(form.id, 100, form.revision, 2, "links", now=NOW)
    result = await capture(edits, VLESS + "\ninvalid", 3)
    assert result.invalid
    assert (await catalog.get(identifier)).value.links[0].uri == VLESS
    assert (await edits.inputs.current(100, now=NOW)).awaiting
    result = await capture(edits, PROXY.encode(), 4)
    assert result.form.phase == "preview"


async def test_url_validation_occurs_outside_sql_and_late_result_cannot_replace_new_form(editor):
    edits, catalog, origin, _ = editor
    entered, finish = asyncio.Event(), asyncio.Event()

    async def download(url):
        async with catalog.database.transaction() as connection:
            await connection.execute("SELECT 1")
        entered.set()
        await finish.wait()
        return VLESS.encode()

    edits.download = download
    form = await edits.begin(origin, Request(action="add", revision=1), 1, now=NOW)
    form = await edits.choose(form.id, 100, form.revision, 2, "links", now=NOW)
    await capture(edits, "Example", 3)
    pending = asyncio.create_task(capture(edits, "https://feeds.example.test/example.txt", 4))
    await entered.wait()
    try:
        await edits.begin(origin, Request(action="add", revision=1), 5, now=NOW)
    finally:
        finish.set()
    with pytest.raises(InputUnavailable):
        await pending
    assert not (await catalog.read()).sources
    assert (await edits.inputs.current(100, now=NOW)).after_update_id == 5


async def test_source_failure_keeps_the_payload_prompt_and_last_good_value(editor):
    edits, catalog, _, _ = editor

    async def failed(url):
        raise SourceFetchError(FetchProblem.NETWORK)

    edits.download = failed
    result = await add_preview(editor, raw="https://feeds.example.test/example.txt")
    assert result is None and (await edits.inputs.current(100, now=NOW)).awaiting
    assert not (await catalog.read()).sources


async def test_stale_catalog_preview_and_wrong_actor_cannot_apply(editor):
    edits, catalog, _, _ = editor
    form = await add_preview(editor)
    await catalog.add(input_value("Other"), revision=1, now=NOW)
    with pytest.raises(SourceConflict):
        await edits.save(form.id, 100, form.revision, 5, now=NOW)
    with pytest.raises(EditUnavailable):
        await edits.save(form.id, 200, form.revision, 5, now=NOW)
    assert len((await catalog.read()).sources) == 1


async def test_cancel_expiry_and_permission_revocation_preserve_catalog(editor):
    edits, catalog, origin, admins = editor
    form = await add_preview(editor)
    admins.remove(100)
    with pytest.raises(NavigationUnavailable):
        await edits.save(form.id, 100, form.revision, 5, now=NOW)
    admins.add(100)
    with pytest.raises(EditUnavailable):
        await edits.get(form.id, 100, now=NOW + timedelta(hours=1))
    await edits.cancel(form.id, 100, form.revision, 6, now=NOW)
    assert not (await catalog.read()).sources
    assert await edits.inputs.current(100, now=NOW) is None
    with pytest.raises(EditUnavailable):
        await edits.get(form.id, 100, now=NOW)


@pytest.mark.parametrize("name", ["", " ", "x" * 61, "First\nSecond"])
async def test_invalid_source_name_keeps_its_prompt_without_publishing(editor, name):
    edits, catalog, origin, _ = editor
    form = await edits.begin(origin, Request(action="add", revision=1), 1, now=NOW)
    await edits.choose(form.id, 100, form.revision, 2, "links", now=NOW)
    result = await capture(edits, name, 3)
    assert result.invalid and not (await catalog.read()).sources
    current = await edits.inputs.current(100, now=NOW)
    assert (await edits.get(current.reference, 100, now=NOW)).phase == "name"


async def test_replayed_payload_is_rejected_before_another_network_read(editor):
    edits, catalog, origin, _ = editor
    calls = []

    async def download(url):
        calls.append(url)
        raise SourceFetchError(FetchProblem.NETWORK)

    edits.download = download
    form = await edits.begin(origin, Request(action="add", revision=1), 1, now=NOW)
    await edits.choose(form.id, 100, form.revision, 2, "links", now=NOW)
    await capture(edits, "Example", 3)
    await capture(edits, "https://feeds.example.test/example.txt", 4)
    with pytest.raises(InputUnavailable):
        await capture(edits, "https://feeds.example.test/example.txt", 4)
    assert len(calls) == 1 and not (await catalog.read()).sources
