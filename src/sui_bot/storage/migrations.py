"""Checked migrations; an applied migration is immutable."""

import hashlib
from dataclasses import dataclass

from sui_bot.storage.database import Database
from sui_bot.storage.wal import enable_wal

CONTENT_SCHEMA = """
CREATE TABLE content (
    key TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    entities_json TEXT NOT NULL DEFAULT '[]',
    revision INTEGER NOT NULL DEFAULT 1,
    deleted INTEGER NOT NULL DEFAULT 0 CHECK(deleted IN (0, 1))
);
"""

CUSTOMER_SCHEMA = """
CREATE TABLE customers (
    customer_ref TEXT PRIMARY KEY,
    telegram_id INTEGER NOT NULL UNIQUE CHECK(telegram_id > 0),
    username TEXT COLLATE NOCASE,
    first_name TEXT NOT NULL,
    last_name TEXT,
    language_code TEXT,
    first_seen_at INTEGER,
    last_seen_at INTEGER NOT NULL
);
"""


@dataclass(frozen=True)
class Migration:
    version: int
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        return hashlib.sha256("\n".join(self.statements).encode()).hexdigest()


MIGRATIONS = (
    Migration(1, (CONTENT_SCHEMA,)),
    Migration(
        2,
        (
            CUSTOMER_SCHEMA,
            "CREATE INDEX customers_activity ON customers(last_seen_at DESC,telegram_id ASC)",
            "CREATE INDEX customers_username ON customers(username)",
        ),
    ),
)


async def migrate(database: Database) -> None:
    database.path.parent.mkdir(parents=True, exist_ok=True)
    async with database.connect() as connection:
        await enable_wal(connection)
        await connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version INTEGER PRIMARY KEY, checksum TEXT NOT NULL)"
        )
        await connection.commit()
    async with database.transaction() as connection:
        async with connection.execute(
            "SELECT version,checksum FROM schema_migrations ORDER BY version"
        ) as cursor:
            rows = list(await cursor.fetchall())
        for index, row in enumerate(rows):
            if (
                index >= len(MIGRATIONS)
                or row["version"] != MIGRATIONS[index].version
                or row["checksum"] != MIGRATIONS[index].checksum
            ):
                raise RuntimeError("Database schema is newer or its migration checksum differs")
        for migration in MIGRATIONS[len(rows) :]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations(version,checksum) VALUES(?,?)",
                (migration.version, migration.checksum),
            )
