"""The intent repository performs no HTTP and never releases a commercial hold."""

from datetime import datetime

from sui_bot.integrations.platega.creation import CreatedInvoice
from sui_bot.payments.issuance import store
from sui_bot.payments.issuance.models import (
    CreationClaim,
    CreationIntent,
    InvoiceParameters,
    Uncertainty,
)
from sui_bot.storage.database import Database


class InvoiceIntents:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def prepare(
        self, order_id: str, customer_ref: str, parameters: InvoiceParameters, *, now: datetime
    ) -> CreationIntent:
        async with self.database.transaction() as connection:
            return await store.prepare(connection, order_id, customer_ref, parameters, now)

    async def get(self, order_id: str, customer_ref: str) -> CreationIntent:
        async with self.database.connect() as connection:
            return await store.require(connection, order_id, customer_ref)

    async def claim(self, order_id: str, customer_ref: str, *, now: datetime) -> CreationClaim:
        async with self.database.transaction() as connection:
            return await store.claim(connection, order_id, customer_ref, now)

    async def unknown(
        self, order_id: str, customer_ref: str, reason: Uncertainty
    ) -> CreationIntent:
        async with self.database.transaction() as connection:
            return await store.unknown(connection, order_id, customer_ref, reason)

    async def complete(
        self, order_id: str, customer_ref: str, invoice: CreatedInvoice, *, now: datetime
    ) -> CreationIntent:
        async with self.database.transaction() as connection:
            return await store.complete(connection, order_id, customer_ref, invoice, now)
