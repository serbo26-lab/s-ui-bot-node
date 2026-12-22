"""Short-lived asynchronous database connections with explicit transactions."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import aiosqlite

from sui_bot.identifiers import positive


@dataclass
class _Action:
    connection: aiosqlite.Connection
    busy: bool = False


class Database:
    def __init__(self, path: Path, *, busy_timeout_ms: int = 30000) -> None:
        positive(busy_timeout_ms)
        if busy_timeout_ms > 30000:
            raise ValueError("Database busy timeout exceeds 30000 milliseconds")
        self.path = path
        self.busy_timeout_ms = busy_timeout_ms
        self._actions: dict[asyncio.Task[object], _Action] = {}
        self._writer = asyncio.Lock()

    @asynccontextmanager
    async def action(self) -> AsyncIterator[None]:
        """Limit reuse to this database and the dispatcher's current task."""
        task = asyncio.current_task()
        if task is None or task in self._actions:
            yield
            return
        async with self._open() as connection:
            self._actions[task] = _Action(connection)
            try:
                yield
            finally:
                del self._actions[task]

    def _available(self) -> _Action | None:
        task = asyncio.current_task()
        action = self._actions.get(task) if task is not None else None
        return action if action is not None and not action.busy else None

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[aiosqlite.Connection]:
        action = self._available()
        if action is None:
            async with self._open() as connection:
                yield connection
            return
        action.busy = True
        try:
            yield action.connection
        except BaseException:
            # Even BEGIN may still be queued on the worker thread after
            # cancellation. Wait behind it before making this handle reusable.
            await action.connection.rollback()
            action.busy = False
            raise
        else:
            if action.connection.in_transaction:
                await action.connection.rollback()
            action.busy = False

    @asynccontextmanager
    async def _open(self) -> AsyncIterator[aiosqlite.Connection]:
        opening = asyncio.create_task(open_connection(self.path))
        try:
            connection = await asyncio.shield(opening)
        except asyncio.CancelledError as cancelled:
            try:
                connection = await opening
                await close_connection(connection)
            except Exception as error:
                # A failed open or cleanup must not turn shutdown into a retry.
                raise cancelled from error
            raise
        try:
            connection.row_factory = aiosqlite.Row
            await connection.execute("PRAGMA foreign_keys=ON")
            await connection.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
            yield connection
        finally:
            await close_connection(connection)

    @asynccontextmanager
    async def _write_slot(self) -> AsyncIterator[None]:
        # Bound only the queue wait, never cancel a transaction already in progress.
        async with asyncio.timeout(self.busy_timeout_ms / 1000):
            await self._writer.acquire()
        try:
            yield
        finally:
            self._writer.release()

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        # Workers and dispatch share one queue even when they use separate connections.
        # BEGIN IMMEDIATE still arbitrates with other databases and processes.
        async with self._write_slot(), self.connect() as connection:
            await connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                await connection.commit()
            except BaseException:
                await connection.rollback()
                raise


async def open_connection(path: Path) -> aiosqlite.Connection:
    return await aiosqlite.connect(path, timeout=30)


async def close_connection(connection: aiosqlite.Connection) -> None:
    closing = asyncio.create_task(connection.close())
    try:
        await asyncio.shield(closing)
    except asyncio.CancelledError as cancelled:
        try:
            await closing
        except Exception as error:
            raise cancelled from error
        raise
