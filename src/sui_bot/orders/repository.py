"""An order ledger grants no ownership or payment permission; application admission is separate."""

from datetime import datetime

from sui_bot.orders import store
from sui_bot.orders.models import Order, PurchasedSnapshot
from sui_bot.storage.database import Database


class OrderLedger:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def reserve(
        self, customer_ref: str, request_key: str, snapshot: PurchasedSnapshot, *, now: datetime
    ) -> Order:
        async with self.database.transaction() as connection:
            return await store.reserve(connection, customer_ref, request_key, snapshot, now=now)

    async def get(self, order_id: str, customer_ref: str) -> Order:
        async with self.database.connect() as connection:
            return await store.get(connection, order_id, customer_ref)

    async def active(self, customer_ref: str) -> Order | None:
        customer = store.CUSTOMER.validate_python(customer_ref)
        async with self.database.connect() as connection:
            return await store.active(connection, customer)
