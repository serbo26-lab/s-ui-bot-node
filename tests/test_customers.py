"""Identity refresh, search and migration guarantees for one customer registry."""

import asyncio
import hashlib
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import CONTENT_SCHEMA, MIGRATIONS, migrate
from sui_bot.storage.timestamps import from_timestamp, to_timestamp
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository

NOW = datetime(2026, 12, 12, 10, 0, 0, 123456, tzinfo=UTC)


def identity(identifier: int = 100, username: str | None = "First_Name") -> TelegramIdentity:
    return TelegramIdentity(telegram_id=identifier, username=username, first_name="Alice")


@pytest.fixture
async def repository(tmp_path: Path) -> CustomerRepository:
    database = Database(tmp_path / "customers.sqlite")
    await migrate(database)
    return CustomerRepository(database)


def test_timestamps_are_aware_and_lossless() -> None:
    assert from_timestamp(to_timestamp(NOW)) == NOW
    alternative = NOW.astimezone(timezone(timedelta(hours=3)))
    assert to_timestamp(alternative) == to_timestamp(NOW)
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError, match="timezone"):
        to_timestamp(naive)


async def test_username_appears_changes_and_disappears_without_changing_identity(repository):
    initial = await repository.observe(identity(username=None), NOW)
    renamed = await repository.observe(identity(username="Renamed"), NOW + timedelta(seconds=1))
    assert renamed.reference == initial.reference
    assert renamed.first_seen_at == NOW
    assert (await repository.directory(query="@rENAMED")).customers == (renamed,)
    final = await repository.observe(identity(username=None), NOW + timedelta(seconds=2))
    assert final.username is None
    assert final.reference == initial.reference
    assert (await repository.directory(query="Renamed")).total == 0
    assert await repository.get(100) == final
    assert await repository.get(101) is None


async def test_old_observation_cannot_restore_an_old_username_or_activity(repository):
    newer = await repository.observe(identity(username="Current"), NOW)
    result = await repository.observe(identity(username="Obsolete"), NOW - timedelta(days=1))
    assert result.reference == newer.reference
    assert result.username == "Current"
    assert result.last_seen_at == NOW
    assert result.first_seen_at == NOW - timedelta(days=1)
    assert (await repository.directory(query="Obsolete")).total == 0


async def test_concurrent_first_messages_create_one_customer_reference(repository):
    values = await asyncio.gather(
        *(repository.observe(identity(), NOW + timedelta(microseconds=i)) for i in range(12))
    )
    assert len({value.reference for value in values}) == 1
    page = await repository.directory()
    assert page.total == 1
    assert page.customers[0].last_seen_at == NOW + timedelta(microseconds=11)
    assert page.customers[0].first_seen_at == NOW


async def test_unknown_imported_registration_date_is_not_fabricated(repository):
    await repository.observe(identity(), NOW)
    async with repository.database.transaction() as connection:
        await connection.execute("UPDATE customers SET first_seen_at=NULL")
    value = await repository.observe(identity(username="Latest"), NOW + timedelta(days=1))
    assert value.first_seen_at is None
    assert value.last_seen_at == NOW + timedelta(days=1)


async def test_numeric_identity_is_unique_but_reused_username_can_be_ambiguous(repository):
    first = await repository.observe(identity(100, "Shared"), NOW)
    second = await repository.observe(identity(200, "SHARED"), NOW + timedelta(seconds=1))
    page = await repository.directory(query="@shared")
    assert page.total == 2
    assert page.customers == (second, first)
    exact = await repository.directory(query="100")
    assert exact.customers == (first,)
    assert exact.total == 1
    assert (await repository.directory(query="missing")).total == 0


async def test_keyset_directory_has_no_missing_or_duplicate_ties(repository):
    for identifier in range(1, 26):
        await repository.observe(identity(identifier), NOW)
    position = None
    seen = []
    while True:
        page = await repository.directory(limit=10, after=position)
        assert page.total == 25
        seen.extend(value.telegram_id for value in page.customers)
        position = page.next_position
        if position is None:
            break
    assert seen == list(range(1, 26))
    second = await repository.directory(query="@First_Name", limit=1)
    assert second.next_position is not None
    third = await repository.directory(query="@First_Name", limit=1, after=second.next_position)
    assert third.customers[0].telegram_id == 2


@pytest.mark.parametrize("query", ["", "@", "0", "-1", "1 OR 1=1", "x" * 66, "9" * 65])
async def test_invalid_queries_are_distinct_from_no_matches(repository, query):
    with pytest.raises(ValueError):
        await repository.directory(query=query)


@pytest.mark.parametrize("limit", [0, 101, True])
async def test_invalid_page_size_is_rejected(repository, limit):
    with pytest.raises(ValueError):
        await repository.directory(limit=limit)


@pytest.mark.parametrize("telegram_id", [0, -1, True, 9_223_372_036_854_775_808])
def test_invalid_telegram_identity_is_rejected(telegram_id):
    with pytest.raises(ValidationError):
        identity(telegram_id)


async def test_upgrade_v1_preserves_formatted_empty_and_deleted_content(tmp_path):
    database = Database(tmp_path / "v1.sqlite")
    checksum = hashlib.sha256(CONTENT_SCHEMA.encode()).hexdigest()
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        await connection.execute(CONTENT_SCHEMA)
        await connection.execute("INSERT INTO schema_migrations VALUES(1,?)", (checksum,))
    content = ContentRepository(database)
    value = RichText("🌐 Kept", (Entity("bold", 3, 4),))
    await content.seed({"formatted": value, "empty": RichText(""), "deleted": RichText("old")})
    await content.delete("deleted", 1)
    await asyncio.gather(migrate(database), migrate(database))
    await migrate(database)
    assert await content.get("formatted") == value
    assert (await content.get("empty")).text == ""
    with pytest.raises(KeyError):
        await content.get("deleted")
    directory = CustomerRepository(database)
    assert (await directory.directory()).total == 0
    async with (
        database.connect() as connection,
        connection.execute("SELECT version,checksum FROM schema_migrations ORDER BY version") as c,
    ):
        versions = [tuple(row) for row in await c.fetchall()]
    assert versions == [(item.version, item.checksum) for item in MIGRATIONS]


@pytest.mark.parametrize("invalid_history", ["gap", "future"])
async def test_missing_or_newer_migration_is_rejected(repository, invalid_history):
    async with repository.database.transaction() as connection:
        if invalid_history == "gap":
            await connection.execute("DELETE FROM schema_migrations WHERE version=1")
        else:
            await connection.execute("INSERT INTO schema_migrations VALUES(999,'unknown')")
    with pytest.raises(RuntimeError, match="schema"):
        await migrate(repository.database)
