"""Read current registry and support facts in one local snapshot without registering."""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sui_bot.identifiers import positive
from sui_bot.storage.database import Database
from sui_bot.users.models import Customer
from sui_bot.users.store import from_row


@dataclass(frozen=True)
class Profile:
    telegram_id: int = field(repr=False)
    customer: Customer | None = field(repr=False)
    tickets: int
    open_tickets: int
    observed_at: datetime


class ProfileRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def read(self, telegram_id: int) -> Profile:
        positive(telegram_id)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            async with connection.execute(
                "SELECT * FROM customers WHERE telegram_id=?", (telegram_id,)
            ) as cursor:
                customer = await cursor.fetchone()
            async with connection.execute(
                "SELECT COUNT(*) AS total,COALESCE(SUM(status<>'closed'),0) AS active "
                "FROM support_tickets WHERE user_id=?",
                (telegram_id,),
            ) as cursor:
                counts = await cursor.fetchone()
        if counts is None:
            raise RuntimeError("Customer support summary is unavailable")
        return Profile(
            telegram_id,
            from_row(customer) if customer is not None else None,
            counts["total"],
            counts["active"],
            datetime.now(UTC),
        )
