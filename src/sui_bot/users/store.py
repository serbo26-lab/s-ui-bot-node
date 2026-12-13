"""Map the single customer registry without inventing missing historical dates."""

import aiosqlite

from sui_bot.storage.timestamps import from_timestamp
from sui_bot.users.models import Customer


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
