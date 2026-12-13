"""Information choices survive restarts and cannot overwrite a concurrent administrator."""

import asyncio

import aiosqlite
import pytest
from pydantic import ValidationError

from sui_bot.information import store
from sui_bot.information.models import (
    MAX_LINKS,
    InformationConflict,
    InformationUnavailable,
    LinkValue,
    Visibility,
)
from sui_bot.information.repository import InformationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate


@pytest.fixture
async def repository(tmp_path):
    database = Database(tmp_path / "information.sqlite")
    await migrate(database)
    return InformationRepository(database)


def link(label="Example document", *, enabled=True):
    return LinkValue(label=label, url="https://documents.example.test/document", enabled=enabled)


def command(repository, operation, identifier, *, revision):
    if operation == "configure":
        value = Visibility(enabled=True, feedback_enabled=True)
        return repository.configure(value, expected_revision=revision)
    if operation == "add":
        return repository.add(link(), expected_revision=revision)
    if operation == "edit":
        return repository.edit(identifier, link("Changed"), expected_revision=revision)
    if operation == "remove":
        return repository.remove(identifier, expected_revision=revision)
    return repository.move(identifier, 1, expected_revision=revision)


async def test_default_is_hidden_and_explicit_choice_survives_restart_and_migration(repository):
    original = await repository.get()
    assert original.revision == 1
    assert original.visibility == Visibility(enabled=False, feedback_enabled=True)
    assert not original.links
    with pytest.raises(InformationUnavailable):
        await repository.get(public=True)
    await repository.configure(
        Visibility(enabled=True, feedback_enabled=False), expected_revision=1
    )
    await migrate(repository.database)
    restored = await InformationRepository(repository.database).get(public=True)
    assert restored.visibility == Visibility(enabled=True, feedback_enabled=False)
    assert restored.revision == 2
    await repository.configure(
        Visibility(enabled=False, feedback_enabled=False), expected_revision=2
    )
    await migrate(repository.database)
    assert not (await repository.get()).visibility.enabled
    with pytest.raises(InformationUnavailable):
        await repository.get(public=True)


async def test_public_projection_hides_disabled_links_without_losing_metadata(repository):
    first = await repository.add(link(), expected_revision=1)
    second = await repository.add(link("Hidden", enabled=False), expected_revision=2)
    await repository.configure(Visibility(enabled=True, feedback_enabled=True), expected_revision=3)
    public = await repository.get(public=True)
    assert [item.id for item in public.links] == [first]
    assert [item.id for item in (await repository.get()).links] == [first, second]
    assert "documents.example.test" not in repr(public)
    assert "Example document" not in repr(public)


async def test_order_edit_remove_and_reinsert_keep_stable_references(repository):
    first = await repository.add(link("One"), expected_revision=1)
    second = await repository.add(link("Two"), expected_revision=2)
    third = await repository.add(link("Three"), expected_revision=3)
    await repository.move(third, -1, expected_revision=4)
    assert [item.id for item in (await repository.get()).links] == [first, third, second]
    await repository.move(first, 1, expected_revision=5)
    await repository.edit(first, link("Renamed", enabled=False), expected_revision=6)
    current = await repository.get()
    assert current.links[1].id == first
    assert current.links[1].value.label == "Renamed"
    assert not current.links[1].value.enabled
    await repository.remove(third, expected_revision=7)
    fourth = await repository.add(link("Four"), expected_revision=8)
    assert [item.id for item in (await repository.get()).links] == [first, second, fourth]
    assert len({first, second, third, fourth}) == 4


@pytest.mark.parametrize("operation", ["configure", "add", "edit", "remove", "move"])
async def test_stale_actions_never_change_current_information(repository, operation):
    identifier = await repository.add(link(), expected_revision=1)
    before = await repository.get()
    pending = command(repository, operation, identifier, revision=1)
    with pytest.raises(InformationConflict):
        await pending
    assert await repository.get() == before


async def test_concurrent_choices_have_one_winner_and_one_reviewable_conflict(repository):
    results = await asyncio.gather(
        repository.configure(Visibility(enabled=True, feedback_enabled=False), expected_revision=1),
        repository.configure(Visibility(enabled=False, feedback_enabled=True), expected_revision=1),
        return_exceptions=True,
    )
    assert sum(item is None for item in results) == 1
    assert sum(isinstance(item, InformationConflict) for item in results) == 1
    assert (await repository.get()).revision == 2


@pytest.mark.parametrize("operation", ["edit", "remove", "move"])
async def test_unknown_reference_does_not_change_revision(repository, operation):
    pending = command(repository, operation, "a" * 32, revision=1)
    with pytest.raises(InformationUnavailable):
        await pending
    assert (await repository.get()).revision == 1


@pytest.mark.parametrize("direction", [-2, 0, 2, True, "1"])
async def test_invalid_moves_are_rejected_without_writes(repository, direction):
    identifier = await repository.add(link(), expected_revision=1)
    before = await repository.get()
    with pytest.raises(ValueError):
        await repository.move(identifier, direction, expected_revision=2)
    assert await repository.get() == before


async def test_boundary_move_does_not_consume_revision(repository):
    identifier = await repository.add(link(), expected_revision=1)
    with pytest.raises(InformationUnavailable):
        await repository.move(identifier, -1, expected_revision=2)
    assert (await repository.get()).revision == 2


async def test_bounded_collection_rejects_overflow_and_accepts_replacement(repository):
    identifiers = [
        await repository.add(link(str(i)), expected_revision=i + 1) for i in range(MAX_LINKS)
    ]
    value = link()
    with pytest.raises(InformationUnavailable):
        await repository.add(value, expected_revision=MAX_LINKS + 1)
    await repository.remove(identifiers[0], expected_revision=MAX_LINKS + 1)
    await repository.add(link(), expected_revision=MAX_LINKS + 2)
    assert len((await repository.get()).links) == MAX_LINKS


async def test_receipt_failure_rolls_back_transaction_local_link_change(repository):
    async def write_with_failed_receipt():
        async with repository.database.transaction() as connection:
            await store.add(connection, link(), expected_revision=1)
            await connection.execute("INSERT INTO information_settings(singleton) VALUES(1)")

    with pytest.raises(aiosqlite.IntegrityError):
        await write_with_failed_receipt()
    assert not (await repository.get()).links
    assert (await repository.get()).revision == 1


@pytest.mark.parametrize("value", [True, 0, -1, 2**63])
async def test_invalid_revision_is_not_coerced(repository, value):
    proposed = link()
    with pytest.raises(ValueError):
        await repository.add(proposed, expected_revision=value)
    assert (await repository.get()).revision == 1


async def test_revision_exhaustion_is_a_conflict_not_sqlite_real_coercion(repository):
    async with repository.database.transaction() as connection:
        await connection.execute("UPDATE information_settings SET revision=?", (2**63 - 1,))
    value = link()
    with pytest.raises(InformationConflict):
        await repository.add(value, expected_revision=2**63 - 1)
    assert not (await repository.get()).links


@pytest.mark.parametrize(
    "values",
    [
        {"label": " "},
        {"label": "Two\nlines"},
        {"label": "😀" * 33},
        {"label": "x\x7f"},
        {"url": "javascript:alert(1)"},
        {"url": "https://user:password@documents.example.test/"},
        {"url": "https://documents.example.test:0/"},
        {"url": "file:///document"},
        {"url": "https://documents.example.test/ two"},
        {"url": "https://[bad/"},
        {"url": "https://documents.example.test/" + "😀" * 1024},
        {"enabled": 1},
    ],
)
def test_invalid_button_input_is_rejected_without_echoing_destination(values):
    with pytest.raises(ValidationError) as error:
        LinkValue.model_validate(
            {"label": "Document", "url": "https://documents.example.test/", **values}
        )
    assert "documents.example.test" not in str(error.value)


@pytest.mark.parametrize(
    "url",
    [
        "http://documents.example.test/",
        "https://documents.example.test/",
        "tg://resolve?domain=example",
    ],
)
def test_supported_button_destinations_are_preserved_exactly(url):
    assert LinkValue(label="Document", url=url).url == url


def test_visibility_requires_explicit_booleans():
    with pytest.raises(ValidationError):
        Visibility(enabled=1, feedback_enabled=True)
