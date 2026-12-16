"""Real bot SQLite verifies stable source IDs, atomic capacity and unchanged native scope."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from sui_bot.external_sources.models import (
    Assignment,
    Definition,
    Delivery,
    Kind,
    Link,
    LinkKind,
    SourceCapacity,
    SourceConflict,
    SourceInput,
    SourceUnavailable,
    require_capacity,
)
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.external_sources.schema import SCHEMA
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.storage.timestamps import to_timestamp
from tests.test_external_source_input import PROXY, VLESS

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def input_value(name="Example"):
    return SourceInput(
        name=name,
        kind=Kind.TEXT,
        delivery=Delivery.LINKS,
        links=(Link(type=LinkKind.EXTERNAL, uri=VLESS),),
    )


def assigned(uris, *, enabled=True, offer_keys=("sample",), trial=False):
    return Definition(
        name="Example",
        kind=Kind.TEXT,
        delivery=Delivery.LINKS,
        links=tuple(Link(type=LinkKind.EXTERNAL, uri=uri) for uri in uris),
        enabled=enabled,
        assignment=Assignment(trial=trial, offer_keys=offer_keys),
    )


@pytest.fixture
async def catalog(tmp_path):
    database = Database(tmp_path / "sources.sqlite")
    await migrate(database)
    # This internal component is not an assembled migration candidate yet.
    async with database.transaction() as connection:
        for statement in SCHEMA:
            await connection.execute(statement)
    return SourceCatalog(database)


async def test_new_source_is_enabled_unassigned_and_duplicate_names_keep_distinct_ids(catalog):
    first = await catalog.add(input_value(), revision=1, now=NOW)
    second = await catalog.add(input_value(), revision=2, now=NOW)
    current = await SourceCatalog(Database(catalog.database.path)).read()
    assert first != second
    assert [row.id for row in current.sources] == [first, second]
    assert current.sources[0].value.enabled
    assert current.sources[0].value.assignment == Assignment()
    assert current.sources[0].checked_at is None
    assert current.sources[0].check_ok is None
    assert "vpn.example.test" not in repr(current.sources[0])


async def test_edit_assign_toggle_and_soft_delete_preserve_identity_and_last_check(catalog):
    identifier = await catalog.add(input_value(), revision=1, now=NOW)
    async with catalog.database.transaction() as connection:
        await connection.execute(
            "UPDATE external_sources SET checked_at=?,check_ok=1 WHERE id=?",
            (to_timestamp(NOW), identifier),
        )
    value = assigned((VLESS,), enabled=False, trial=True)
    await catalog.edit(identifier, value, revision=2, now=NOW + timedelta(seconds=1))
    edited = await catalog.get(identifier)
    assert edited.id == identifier
    assert edited.value == value
    assert edited.checked_at == NOW
    replacement = assigned((PROXY,), trial=True)
    await catalog.edit(identifier, replacement, revision=3, now=NOW + timedelta(seconds=2))
    assert (await catalog.get(identifier)).checked_at is None
    await catalog.remove(identifier, revision=4, now=NOW + timedelta(seconds=3))
    tombstone = await catalog.get(identifier)
    assert tombstone.id == identifier
    assert tombstone.value is None
    assert not (await catalog.read()).sources
    next_id = await catalog.add(input_value(), revision=5, now=NOW + timedelta(seconds=4))
    assert next_id > identifier


async def test_competing_changes_and_stale_or_deleted_targets_never_overwrite(catalog):
    results = await asyncio.gather(
        catalog.add(input_value("A"), revision=1, now=NOW),
        catalog.add(input_value("B"), revision=1, now=NOW),
        return_exceptions=True,
    )
    assert sum(isinstance(row, int) for row in results) == 1
    assert sum(isinstance(row, SourceConflict) for row in results) == 1
    current = await catalog.read()
    identifier = current.sources[0].id
    with pytest.raises(SourceConflict):
        await catalog.remove(identifier, revision=1, now=NOW)
    assert await catalog.read() == current
    await catalog.remove(identifier, revision=2, now=NOW)
    with pytest.raises(SourceUnavailable):
        await catalog.edit(identifier, assigned((VLESS,)), revision=3, now=NOW)
    assert (await catalog.get(identifier)).value is None


async def test_invalid_cached_state_fails_closed_instead_of_a_false_empty_source(catalog):
    await catalog.add(input_value(), revision=1, now=NOW)
    async with catalog.database.transaction() as connection:
        await connection.execute("UPDATE external_sources SET definition_json='{}'")
    with pytest.raises(SourceUnavailable):
        await catalog.read()


async def test_aggregate_capacity_rejection_rolls_back_whole_assignment_change(catalog):
    uris = tuple(PROXY + str(index) for index in range(1000))
    large = SourceInput(
        name="First",
        kind=Kind.TEXT,
        delivery=Delivery.LINKS,
        links=tuple(Link(type=LinkKind.EXTERNAL, uri=uri) for uri in uris),
    )
    first = await catalog.add(large, revision=1, now=NOW)
    second = await catalog.add(large.model_copy(update={"name": "Second"}), revision=2, now=NOW)
    third = await catalog.add(large.model_copy(update={"name": "Third"}), revision=3, now=NOW)
    await catalog.edit(first, assigned(uris), revision=4, now=NOW)
    different = tuple(PROXY + "other" + str(index) for index in range(1000))
    await catalog.edit(second, assigned(different), revision=5, now=NOW)
    before = await catalog.read()
    with pytest.raises(SourceCapacity):
        await catalog.edit(third, assigned((VLESS,)), revision=6, now=NOW)
    assert await catalog.read() == before


def test_source_count_dedup_population_and_disabled_assignment_capacity_are_distinct():
    small = assigned((VLESS,))
    require_capacity((small,) * 64)
    with pytest.raises(SourceCapacity):
        require_capacity((small,) * 65)
    many = tuple(PROXY + str(index) for index in range(1000))
    other = tuple(PROXY + "other" + str(index) for index in range(1000))
    require_capacity((assigned(many), assigned(many), assigned(other)))
    require_capacity((assigned(many), assigned(other), assigned((VLESS,), offer_keys=("other",))))
    require_capacity((assigned(many), assigned(other), assigned((VLESS,), enabled=False)))
    with pytest.raises(SourceCapacity):
        require_capacity(
            (
                assigned(many, trial=True),
                assigned(other, trial=True),
                assigned((VLESS,), trial=True),
            )
        )


def test_native_subscription_stays_one_url_and_mixed_delivery_is_rejected():
    url = "http://127.0.0.1:18080/example.txt"
    native = SourceInput(
        name="Example",
        kind=Kind.URL,
        delivery=Delivery.SUB,
        source_url=url,
        links=(Link(type=LinkKind.SUB, uri=url),),
    )
    assert len(native.links) == 1
    invalid = native.model_dump()
    invalid["links"] = [Link(type=LinkKind.EXTERNAL, uri=VLESS).model_dump()]
    with pytest.raises(ValidationError):
        SourceInput.model_validate(invalid)


def test_assignment_byte_capacity_counts_utf8_even_with_fewer_than_fifty_links():
    definitions = tuple(
        assigned(tuple(PROXY + "😀" * 7000 + str(group) + str(index) for index in range(9)))
        for group in range(5)
    )
    with pytest.raises(SourceCapacity):
        require_capacity(definitions)


@pytest.mark.parametrize(
    "change",
    [
        {"source_url": "https://feeds.example.test/list"},
        {"name": "A\nB"},
        {"links": ()},
        {"links": (Link(type=LinkKind.EXTERNAL, uri=VLESS),) * 2},
    ],
)
def test_invalid_definition_cannot_bypass_input_semantics(change):
    values = {**input_value().model_dump(), **change}
    with pytest.raises(ValidationError):
        SourceInput.model_validate(values)
