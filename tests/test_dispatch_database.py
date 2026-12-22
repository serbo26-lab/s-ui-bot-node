"""One action may reuse SQLite, never a transaction belonging to a peer."""

import asyncio

import pytest

from sui_bot.storage.database import Database


async def test_action_reuses_connections_but_observes_commits_and_discards_open_work(tmp_path):
    db = Database(tmp_path / "test.sqlite")
    async with db.action():
        async with db.transaction() as first:
            await first.execute("CREATE TABLE sample (n INTEGER)")
            await first.execute("INSERT INTO sample VALUES (1)")
        async with db.connect() as second:
            assert first is second
            assert not second.in_transaction
            await second.execute("INSERT INTO sample VALUES (2)")
        async with Database(db.path).transaction() as other:
            await other.execute("INSERT INTO sample VALUES (3)")
        async with db.connect() as third:
            assert third is first
            assert not third.in_transaction
            rows = await third.execute_fetchall("SELECT n FROM sample ORDER BY n")
            assert [r[0] for r in rows] == [1, 3]
    with pytest.raises(ValueError):
        await first.execute("SELECT 1")


async def test_action_does_not_cross_task_database_or_nested_checkout(tmp_path):
    db = Database(tmp_path / "test.sqlite")
    other = Database(tmp_path / "other.sqlite")

    async def child():
        async with db.connect() as conn:
            return conn

    async with db.action():
        async with db.connect() as first, db.connect() as second, other.connect() as third:
            assert first is not second
            assert third is not first
        assert await asyncio.create_task(child()) is not first
        async with db.action(), db.connect() as again:
            assert again is first
        async with db.connect() as last:
            assert last is first
    async with db.action(), db.connect() as following:
        assert following is not first


async def test_cancellation_releases_the_writer_and_rolls_back(tmp_path):
    db = Database(tmp_path / "test.sqlite")
    entered = asyncio.Event()

    async def cancelled():
        async with db.action(), db.transaction() as conn:
            await conn.execute("CREATE TABLE unfinished (n INTEGER)")
            entered.set()
            await asyncio.Future()

    task = asyncio.create_task(cancelled())
    await asyncio.wait_for(entered.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    async with asyncio.timeout(5), db.action(), db.transaction() as conn:
        await conn.execute("CREATE TABLE unfinished (n INTEGER)")


async def test_timed_out_begin_cannot_poison_the_next_checkout(tmp_path):
    db = Database(tmp_path / "test.sqlite", busy_timeout_ms=3000)
    started = asyncio.Event()
    release = asyncio.Event()
    observed = asyncio.Event()
    loop = asyncio.get_running_loop()

    async def writer():
        # Bypass the local queue so cancellation still interrupts a real SQLite wait.
        async with Database(db.path).transaction() as conn:
            await conn.execute("CREATE TABLE sample (n INTEGER)")
            started.set()
            await release.wait()

    timeout = asyncio.timeout(2)

    async def blocked_checkout():
        async with timeout, db.transaction():
            pytest.fail("The second writer must be waiting")

    owner = asyncio.create_task(writer())
    await asyncio.wait_for(started.wait(), 5)
    async with db.action():
        async with db.connect() as conn:

            def observe(statement):
                if statement == "BEGIN IMMEDIATE":
                    loop.call_soon_threadsafe(cancel)

            def cancel():
                if not timeout.expired():
                    observed.set()
                    timeout.reschedule(loop.time())
                    loop.call_later(0.1, release.set)

            await conn.set_trace_callback(observe)
        try:
            with pytest.raises(TimeoutError):
                await blocked_checkout()
        finally:
            release.set()
            await owner
        assert observed.is_set()
        async with db.transaction() as again:
            assert again is conn
            await again.execute("INSERT INTO sample VALUES (1)")


async def test_worker_and_dispatch_share_fifo_but_reads_remain_independent(tmp_path):
    db = Database(tmp_path / "fifo.sqlite")
    worker_ready = asyncio.Event()
    action_ready = asyncio.Event()

    async def write(n, ready):
        ready.set()
        async with db.transaction() as conn:
            await conn.execute("INSERT INTO sample VALUES (?)", (n,))

    async def dispatch():
        async with db.action():
            await write(2, action_ready)

    async with db.transaction() as conn:
        await conn.execute("CREATE TABLE sample (n INTEGER)")
    async with (
        asyncio.timeout(5),
        asyncio.TaskGroup() as tasks,
        db.action(),
        db.transaction() as owner,
    ):
        await owner.execute("INSERT INTO sample VALUES (0)")
        tasks.create_task(write(1, worker_ready))
        await worker_ready.wait()
        tasks.create_task(dispatch())
        await action_ready.wait()
        async with db.connect() as reader:
            assert not await reader.execute_fetchall("SELECT n FROM sample")
    async with db.connect() as reader:
        rows = await reader.execute_fetchall("SELECT n FROM sample ORDER BY rowid")
        assert [row[0] for row in rows] == [0, 1, 2]


async def test_action_times_out_before_begin_while_worker_owns_the_queue(tmp_path):
    db = Database(tmp_path / "timeout.sqlite", busy_timeout_ms=50)
    statements = []

    async def waiting_action():
        async with db.action():
            async with db.connect() as conn:
                await conn.set_trace_callback(statements.append)
            async with db.transaction():
                pytest.fail("A queued action must wait for the active worker")

    async with db.transaction() as owner:
        waiting = asyncio.create_task(waiting_action())
        with pytest.raises(TimeoutError):
            await waiting
        assert "BEGIN IMMEDIATE" not in statements
        await owner.execute("CREATE TABLE sample (n INTEGER)")
    async with db.transaction() as conn:
        await conn.execute("INSERT INTO sample VALUES (1)")
