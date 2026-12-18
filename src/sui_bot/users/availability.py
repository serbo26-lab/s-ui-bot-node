"""Messaging facts extend the one customer registry, never native access ownership."""

from dataclasses import dataclass
from datetime import datetime

import aiosqlite

from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.users.repository import TGID

SCHEMA = (
    "ALTER TABLE customers ADD COLUMN message_unreachable_at INTEGER",
    "ALTER TABLE customers ADD COLUMN message_reachable_at INTEGER",
)

UPDATES = {
    True: "UPDATE customers SET message_reachable_at="
    "MAX(COALESCE(message_reachable_at,?),?) WHERE telegram_id=?",
    False: "UPDATE customers SET message_unreachable_at="
    "MAX(COALESCE(message_unreachable_at,?),?) WHERE telegram_id=?",
}

UNREACHABLE = (
    "COALESCE(message_unreachable_at,0)>MAX(last_seen_at,COALESCE(message_reachable_at,0))"
)


@dataclass(frozen=True)
class KnownRecipient:
    telegram_id: int
    unreachable: bool = False

    def __post_init__(self) -> None:
        TGID.validate_python(self.telegram_id)
        if type(self.unreachable) is not bool:
            raise ValueError("Messaging availability must be explicit")


async def record(
    connection: aiosqlite.Connection, telegram_id: int, *, reachable: bool, at: datetime
) -> None:
    identifier = TGID.validate_python(telegram_id)
    if type(reachable) is not bool:
        raise ValueError("Messaging availability must be explicit")
    timestamp = to_timestamp(at)
    # Unknown numeric DM recipients do not become known bot users through a send.
    await connection.execute(UPDATES[reachable], (timestamp, timestamp, identifier))


class KnownUsers:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def can_message(self, telegram_id: int) -> bool:
        """Check one registry member using the same evidence as the known-user list."""
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT 1 FROM customers WHERE telegram_id=? AND NOT (" + UNREACHABLE + ")",
                (TGID.validate_python(telegram_id),),
            ) as cursor,
        ):
            return await cursor.fetchone() is not None

    async def read(self) -> tuple[KnownRecipient, ...]:
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT telegram_id," + UNREACHABLE + " FROM customers ORDER BY telegram_id"
            ) as cursor,
        ):
            return tuple(KnownRecipient(row[0], bool(row[1])) for row in await cursor.fetchall())
