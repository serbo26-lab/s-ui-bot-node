"""Use actual SQLite locks to verify initialization recovery and failure bounds."""

import asyncio
import sqlite3

import aiosqlite
import pytest

from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate
from sui_bot.storage.wal import enable_wal


@pytest.fixture
def locked_database(tmp_path):
    path = tmp_path / "locked.sqlite"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE retained(value TEXT)")
    connection.execute("INSERT INTO retained VALUES('kept')")
    connection.commit()
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield path, connection
    finally:
        connection.rollback()
        connection.close()


async def test_real_journal_mode_lock_recovers_after_writer_releases(locked_database):
    path, blocker = locked_database
    async with aiosqlite.connect(path, timeout=0) as connection:
        task = asyncio.create_task(enable_wal(connection))
        await asyncio.sleep(0.06)
        assert not task.done()
        blocker.commit()
        await task
        async with connection.execute("PRAGMA journal_mode") as cursor:
            assert (await cursor.fetchone())[0] == "wal"
        async with connection.execute("SELECT value FROM retained") as cursor:
            assert (await cursor.fetchone())[0] == "kept"


async def test_real_lock_failure_is_bounded_and_not_silently_ignored(locked_database, monkeypatch):
    path, blocker = locked_database
    monkeypatch.setattr("sui_bot.storage.wal.WAL_INITIALIZATION_SECONDS", 0.02)
    async with aiosqlite.connect(path, timeout=0) as connection:
        with pytest.raises(TimeoutError):
            await enable_wal(connection)
    assert blocker.in_transaction


async def test_readonly_failure_is_not_retried(tmp_path):
    path = tmp_path / "readonly.sqlite"
    with sqlite3.connect(path) as original:
        original.execute("CREATE TABLE retained(value TEXT)")
    original.close()
    async with aiosqlite.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0) as connection:
        with pytest.raises(sqlite3.OperationalError) as error:
            await enable_wal(connection)
    assert error.value.sqlite_errorcode & 0xFF == sqlite3.SQLITE_READONLY


async def test_refused_wal_mode_is_not_reported_as_success():
    async with aiosqlite.connect(":memory:") as connection:
        with pytest.raises(RuntimeError, match="unavailable"):
            await enable_wal(connection)


async def test_initialization_cancellation_is_propagated(locked_database):
    path, _ = locked_database
    async with aiosqlite.connect(path, timeout=0) as connection:
        task = asyncio.create_task(enable_wal(connection))
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def test_many_initializers_converge_without_duplicate_versions(tmp_path):
    database = Database(tmp_path / "concurrent.sqlite")
    await asyncio.gather(*(migrate(database) for _ in range(10)))
    async with (
        database.connect() as connection,
        connection.execute(
            "SELECT version,checksum FROM schema_migrations ORDER BY version"
        ) as cursor,
    ):
        versions = [tuple(row) for row in await cursor.fetchall()]
    assert versions == [(item.version, item.checksum) for item in MIGRATIONS]
