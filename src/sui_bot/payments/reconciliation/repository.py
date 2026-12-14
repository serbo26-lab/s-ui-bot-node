"""Explicit queue access performs no provider request or financial write."""

from datetime import datetime
from uuid import UUID

from sui_bot.integrations.platega.models import identifier
from sui_bot.payments.reconciliation import queue
from sui_bot.payments.reconciliation.models import Claim, Work
from sui_bot.storage.database import Database


class ReconciliationWork:
    def __init__(self, database: Database, merchant_id: UUID | str) -> None:
        self.database, self.merchant_id = database, identifier(merchant_id)

    async def get(self, transaction_id: UUID | str) -> Work | None:
        transaction = identifier(transaction_id)
        async with self.database.connect() as connection:
            return await queue.get(connection, self.merchant_id, transaction)

    async def claim(
        self, *, now: datetime, transaction_id: UUID | str | None = None
    ) -> Claim | None:
        transaction = identifier(transaction_id) if transaction_id is not None else None
        async with self.database.transaction() as connection:
            return await queue.claim(connection, self.merchant_id, now, transaction)
