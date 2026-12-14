"""Map the single customer registry without inventing missing historical dates."""

import aiosqlite
from pydantic import TypeAdapter

from sui_bot.storage.timestamps import from_timestamp
from sui_bot.users.models import Customer, TelegramId

TGID = TypeAdapter(TelegramId)


async def reference_for_actor(connection: aiosqlite.Connection, actor_id: int) -> str | None:
    actor = TGID.validate_python(actor_id)
    async with connection.execute(
        "SELECT customer_ref FROM customers WHERE telegram_id=?", (actor,)
    ) as cursor:
        row = await cursor.fetchone()
    return str(row[0]) if row is not None else None


def from_row(row: aiosqlite.Row) -> Customer:
    return Customer(
        reference=row["customer_ref"],
        telegram_id=row["telegram_id"],
        username=row["username"],
        first_name=row["first_name"],
        last_name=row["last_name"],
        language_code=row["language_code"],
        first_seen_at=(
            from_timestamp(row["first_seen_at"]) if row["first_seen_at"] is not None else None
        ),
        last_seen_at=from_timestamp(row["last_seen_at"]),
    )
