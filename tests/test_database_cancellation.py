"""Cancellation cannot orphan a real connection still being opened by its worker thread."""

import asyncio
import sqlite3
import threading

import pytest

from sui_bot.storage.database import Database


async def test_cancellation_during_open_waits_for_the_real_connection_and_closes_it(
    tmp_path, monkeypatch
):
    started, released, closed = threading.Event(), threading.Event(), threading.Event()
    connect = sqlite3.connect

    class Tracked(sqlite3.Connection):
        def close(self):
            super().close()
            closed.set()

    def blocked(*args, **kwargs):
        connection = connect(*args, **kwargs, factory=Tracked)
        started.set()
        assert released.wait(5)
        return connection

    monkeypatch.setattr(sqlite3, "connect", blocked)
    database = Database(tmp_path / "cancelled-open.sqlite")

    async def open_and_use():
        async with database.connect() as connection:
            await connection.execute("SELECT 1")

    task = asyncio.create_task(open_and_use())
    try:
        assert await asyncio.to_thread(started.wait, 3)
        task.cancel()
    finally:
        released.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set()


async def test_cancellation_of_an_active_transaction_rolls_back_before_close(tmp_path):
    database = Database(tmp_path / "cancelled-write.sqlite")
    async with database.transaction() as connection:
        await connection.execute("CREATE TABLE retained(value TEXT)")
    entered = asyncio.Event()

    async def write():
        async with database.transaction() as connection:
            await connection.execute("INSERT INTO retained VALUES('must roll back')")
            entered.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(write())
    await asyncio.wait_for(entered.wait(), timeout=3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    async with (
        database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM retained") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0


@pytest.mark.parametrize("stage", ["open", "cleanup", "close"])
async def test_sqlite_failure_does_not_replace_cancellation(tmp_path, monkeypatch, stage):
    from unittest.mock import AsyncMock

    from sui_bot.storage import database

    entered, release = asyncio.Event(), asyncio.Event()
    error = sqlite3.OperationalError("unavailable")
    connection = AsyncMock()

    async def opening(path):
        entered.set()
        await release.wait()
        if stage == "open":
            raise error
        return connection

    async def closing():
        entered.set()
        await release.wait()
        raise error

    connection.close.side_effect = closing
    monkeypatch.setattr(database, "open_connection", opening)

    async def run():
        if stage == "close":
            await database.close_connection(connection)
        else:
            async with Database(tmp_path / "example.sqlite").connect():
                pytest.fail("cancelled connection must not be used")

    task = asyncio.create_task(run())
    await asyncio.wait_for(entered.wait(), timeout=3)
    task.cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError) as caught:
        await task
    assert caught.value.__cause__ is error
    assert connection.close.await_count == int(stage != "open")
