"""One customer registry, atomic identity refresh and bounded directory reads."""

import json
from collections.abc import Collection
from datetime import datetime
from uuid import uuid4

from pydantic import TypeAdapter, ValidationError

from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.users.models import (
    Customer,
    DirectoryPage,
    DirectoryPosition,
    TelegramId,
    TelegramIdentity,
    Username,
)
from sui_bot.users.store import from_row

TGID = TypeAdapter(TelegramId)
USERNAME = TypeAdapter(Username)


def _lookup(query: str | None) -> tuple[str, tuple[int | str, ...]]:
    if query is None:
        return "1=1", ()
    value = query.strip()
    if not value or len(value) > 65:
        raise ValueError("Enter a positive TGID or an exact Telegram username")
    try:
        if value.isascii() and value.isdecimal():
            return "telegram_id=?", (TGID.validate_python(int(value)),)
        return "username=?", (USERNAME.validate_python(value.removeprefix("@")),)
    except ValidationError:
        raise ValueError("Enter a positive TGID or an exact Telegram username") from None


def search_query(value: str) -> str:
    """Share the directory's exact query grammar with contextual text input."""
    _lookup(value)
    return value.strip()


class CustomerRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def observe(self, identity: TelegramIdentity, at: datetime) -> Customer:
        timestamp = to_timestamp(at)
        async with self.database.transaction() as connection:
            await connection.execute(
                "INSERT INTO customers(customer_ref,telegram_id,username,first_name,last_name,"
                "language_code,first_seen_at,last_seen_at) VALUES(?,?,?,?,?,?,?,?) "
                "ON CONFLICT(telegram_id) DO UPDATE SET "
                "first_seen_at=MIN(customers.first_seen_at,excluded.first_seen_at),"
                "last_seen_at=MAX(customers.last_seen_at,excluded.last_seen_at),"
                "username=CASE WHEN excluded.last_seen_at>=customers.last_seen_at "
                "THEN excluded.username ELSE customers.username END,"
                "first_name=CASE WHEN excluded.last_seen_at>=customers.last_seen_at "
                "THEN excluded.first_name ELSE customers.first_name END,"
                "last_name=CASE WHEN excluded.last_seen_at>=customers.last_seen_at "
                "THEN excluded.last_name ELSE customers.last_name END,"
                "language_code=CASE WHEN excluded.last_seen_at>=customers.last_seen_at "
                "THEN excluded.language_code ELSE customers.language_code END",
                (
                    "cu_" + uuid4().hex,
                    identity.telegram_id,
                    identity.username,
                    identity.first_name,
                    identity.last_name,
                    identity.language_code,
                    timestamp,
                    timestamp,
                ),
            )
            async with connection.execute(
                "SELECT * FROM customers WHERE telegram_id=?", (identity.telegram_id,)
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                raise RuntimeError("Customer disappeared inside an identity transaction")
            return from_row(row)

    async def get(self, telegram_id: int) -> Customer | None:
        identifier = TGID.validate_python(telegram_id)
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT * FROM customers WHERE telegram_id=?", (identifier,)
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return from_row(row) if row is not None else None

    async def directory(
        self,
        *,
        query: str | None = None,
        limit: int = 10,
        after: DirectoryPosition | None = None,
        telegram_ids: Collection[int] | None = None,
    ) -> DirectoryPage:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Directory page size must be an integer between 1 and 100")
        where, parameters = _lookup(query)
        if telegram_ids is not None:
            identifiers = sorted({TGID.validate_python(identifier) for identifier in telegram_ids})
            where += " AND telegram_id IN (SELECT value FROM json_each(?))"
            parameters += (json.dumps(identifiers),)
        position = ""
        args = parameters
        if after is not None:
            timestamp = to_timestamp(after.last_seen_at)
            position = " AND (last_seen_at<? OR (last_seen_at=? AND telegram_id>?))"
            args += (timestamp, timestamp, TGID.validate_python(after.telegram_id))
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            async with connection.execute(
                "SELECT COUNT(*) FROM customers WHERE " + where, parameters
            ) as cursor:
                count = await cursor.fetchone()
            async with connection.execute(
                "SELECT * FROM customers WHERE "
                + where
                + position
                + " ORDER BY last_seen_at DESC,telegram_id ASC LIMIT ?",
                (*args, limit + 1),
            ) as cursor:
                rows = list(await cursor.fetchall())
        if count is None:
            raise RuntimeError("Customer directory count is unavailable")
        customers = tuple(from_row(row) for row in rows[:limit])
        last = customers[-1] if len(rows) > limit else None
        next_position = (
            DirectoryPosition(last.last_seen_at, last.telegram_id) if last is not None else None
        )
        return DirectoryPage(customers, count[0], next_position)
