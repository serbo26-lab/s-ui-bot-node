"""An order ledger grants no ownership or payment permission; application admission is separate."""

from datetime import datetime

from sui_bot.orders import store
from sui_bot.orders.codec import decode
from sui_bot.orders.models import Order, OrderSnapshot, OrderUnavailable
from sui_bot.storage.database import Database


class OrderLedger:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def reserve(
        self, customer_ref: str, request_key: str, snapshot: OrderSnapshot, *, now: datetime
    ) -> Order:
        async with self.database.transaction() as connection:
            return await store.reserve(connection, customer_ref, request_key, snapshot, now=now)

    async def get(self, order_id: str, customer_ref: str) -> Order:
        customer = store.CUSTOMER.validate_python(customer_ref)
        identifier = store.REQUEST.validate_python(order_id)
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT * FROM commercial_orders WHERE id=? AND customer_ref=?",
                (identifier, customer),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        if row is None:
            raise OrderUnavailable()
        return decode(row)

    async def active(self, customer_ref: str) -> Order | None:
        customer = store.CUSTOMER.validate_python(customer_ref)
        async with self.database.connect() as connection:
            return await store.active(connection, customer)
