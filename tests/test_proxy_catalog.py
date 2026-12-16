"""Stable URL identities and one catalog revision survive concurrent administration."""

import asyncio
from datetime import UTC, datetime

import pytest

from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.telegram_proxies.models import (
    Audience,
    Mode,
    ProxyConflict,
    ProxyUnavailable,
    Settings,
    Value,
)
from sui_bot.telegram_proxies.repository import ProxyCatalog
from sui_bot.telegram_proxies.schema import SCHEMA

NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
async def catalog(tmp_path):
    database = Database(tmp_path / "catalog.sqlite")
    await migrate(database)
    # This independent component is not an assembled migration candidate yet.
    async with database.transaction() as connection:
        for statement in SCHEMA:
            await connection.execute(statement)
    return ProxyCatalog(database)


def value(title="Example", mode=Mode.INHERIT):
    return Value(
        title=title, url="tg://proxy?server=example.test&port=443&secret=example", mode=mode
    )


async def test_default_hidden_configuration_and_duplicate_urls_preserve_numeric_identities(catalog):
    assert not (await catalog.read()).settings.enabled
    first = await catalog.add(value(), revision=1, now=NOW)
    second = await catalog.add(value(), revision=2, now=NOW)
    assert first != second
    await catalog.configure(Settings(enabled=True, audience=Audience.ACCESS), revision=3)
    current = await ProxyCatalog(Database(catalog.database.path)).read()
    assert tuple(row.id for row in current.entries) == (first, second)
    assert current.settings.audience == Audience.ACCESS
    assert current.revision == 4


async def test_edit_move_remove_preserve_other_urls_modes_and_existing_identity(catalog):
    first = await catalog.add(value("First", Mode.PUBLIC), revision=1, now=NOW)
    second = await catalog.add(value("Second"), revision=2, now=NOW)
    await catalog.move(second, -1, revision=3)
    assert tuple(row.id for row in (await catalog.read()).entries) == (second, first)
    await catalog.edit(first, value("Renamed", Mode.PAID), revision=4, now=NOW)
    row = (await catalog.read()).entries[1]
    assert row.id == first
    assert row.value.mode == Mode.PAID
    await catalog.remove(second, revision=5)
    assert (await catalog.read()).entries == (row,)
    third = await catalog.add(value(), revision=6, now=NOW)
    assert third > second


async def test_parallel_changes_share_one_revision_without_silent_overwrite(catalog):
    outcomes = await asyncio.gather(
        catalog.add(value("A"), revision=1, now=NOW),
        catalog.add(value("B"), revision=1, now=NOW),
        return_exceptions=True,
    )
    assert sum(isinstance(row, int) for row in outcomes) == 1
    assert sum(isinstance(row, ProxyConflict) for row in outcomes) == 1
    assert len((await catalog.read()).entries) == 1


async def test_stale_missing_and_out_of_bounds_operations_leave_catalog_unchanged(catalog):
    identifier = await catalog.add(value(), revision=1, now=NOW)
    before = await catalog.read()
    with pytest.raises(ProxyConflict):
        await catalog.remove(identifier, revision=1)
    with pytest.raises(ProxyUnavailable):
        await catalog.remove(999, revision=2)
    with pytest.raises(ProxyUnavailable):
        await catalog.move(identifier, -1, revision=2)
    assert await catalog.read() == before
