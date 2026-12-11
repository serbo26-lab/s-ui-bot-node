"""Checked migrations; an applied migration is immutable."""

import hashlib

from sui_bot.storage.database import Database

CONTENT_SCHEMA = """
CREATE TABLE content (
    key TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    entities_json TEXT NOT NULL DEFAULT '[]',
    revision INTEGER NOT NULL DEFAULT 1,
    deleted INTEGER NOT NULL DEFAULT 0 CHECK(deleted IN (0, 1))
);
"""


async def migrate(database: Database) -> None:
    database.path.parent.mkdir(parents=True, exist_ok=True)
    checksum = hashlib.sha256(CONTENT_SCHEMA.encode()).hexdigest()
    async with database.connect() as connection:
        await connection.execute("PRAGMA journal_mode=WAL")
        await connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version INTEGER PRIMARY KEY, checksum TEXT NOT NULL)"
        )
        await connection.commit()
    async with database.transaction() as connection:
        async with connection.execute("SELECT version,checksum FROM schema_migrations") as cursor:
            rows = await cursor.fetchall()
        if any(row["version"] != 1 or row["checksum"] != checksum for row in rows):
            raise RuntimeError("Database schema is newer or its migration checksum differs")
        if not rows:
            await connection.execute(CONTENT_SCHEMA)
            await connection.execute(
                "INSERT INTO schema_migrations(version,checksum) VALUES(1,?)", (checksum,)
            )
