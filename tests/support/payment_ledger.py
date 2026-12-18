"""Reconciliation writes verified money only; remote reads never hold a SQL writer."""

from datetime import datetime
from uuid import UUID

from sui_bot.integrations.platega.verification import verify_payment
from sui_bot.payments import store
from sui_bot.payments.models import (
    PaymentReader,
    PaymentReceipt,
    PaymentReference,
    PaymentUnavailable,
)
from sui_bot.storage.database import Database


class PaymentEvidenceLedger:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def register(
        self,
        order_id: str,
        customer_ref: str,
        transaction_id: UUID | str,
        merchant_id: UUID | str,
        *,
        now: datetime,
    ) -> PaymentReference:
        async with self.database.transaction() as connection:
            return await store.register(
                connection, order_id, customer_ref, transaction_id, merchant_id, now
            )

    async def reference(self, order_id: str, customer_ref: str) -> PaymentReference:
        async with self.database.connect() as connection:
            result = await store.reference(connection, order_id, customer_ref)
        if result is None:
            raise PaymentUnavailable()
        return result

    async def receipt(self, order_id: str, customer_ref: str) -> PaymentReceipt | None:
        async with self.database.connect() as connection:
            selected = await store.reference(connection, order_id, customer_ref)
            if selected is None:
                raise PaymentUnavailable()
            return await store.receipt(connection, selected)

    async def verify(
        self, order_id: str, customer_ref: str, reader: PaymentReader, *, now: datetime
    ) -> PaymentReceipt:
        selected = await self.reference(order_id, customer_ref)
        observed = await reader.transaction(selected.expected.transaction_id)
        evidence = verify_payment(selected.expected, observed)
        async with self.database.transaction() as connection:
            return await store.record(connection, selected, evidence, now)
