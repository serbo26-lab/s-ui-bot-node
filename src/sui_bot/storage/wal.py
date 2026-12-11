"""Bound the exclusive journal-mode transition during concurrent initialization."""

import asyncio
import sqlite3

import aiosqlite


async def enable_wal(connection: aiosqlite.Connection, *, timeout: float = 30) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        try:
            async with connection.execute("PRAGMA journal_mode=WAL") as cursor:
                row = await cursor.fetchone()
            if row is None or str(row[0]).lower() != "wal":
                raise RuntimeError("SQLite WAL mode is unavailable")
            return
        except sqlite3.OperationalError as error:
            # journal_mode can fail immediately despite SQLite's busy timeout.
            busy = getattr(error, "sqlite_errorcode", 0) & 0xFF
            remaining = deadline - loop.time()
            if busy not in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED} or remaining <= 0:
                raise
            await asyncio.sleep(min(0.05, remaining))
