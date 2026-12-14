"""Short-lived asynchronous database connections with explicit transactions."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

from sui_bot.identifiers import positive


class Database:
    def __init__(self, path: Path, *, busy_timeout_ms: int = 30000) -> None:
        positive(busy_timeout_ms)
        if busy_timeout_ms > 30000:
            raise ValueError("Database busy timeout exceeds 30000 milliseconds")
        self.path = path
        self.busy_timeout_ms = busy_timeout_ms

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[aiosqlite.Connection]:
        opening = asyncio.create_task(open_connection(self.path))
        try:
            connection = await asyncio.shield(opening)
        except asyncio.CancelledError:
            connection = await opening
            await close_connection(connection)
            raise
        try:
            connection.row_factory = aiosqlite.Row
            await connection.execute("PRAGMA foreign_keys=ON")
            await connection.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
            yield connection
        finally:
            await close_connection(connection)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        async with self.connect() as connection:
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
    except asyncio.CancelledError:
        await closing
        raise
