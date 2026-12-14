"""Internal owner-scoped reads perform no HTTP, writes or background recovery."""

from sui_bot.orders import store as orders
from sui_bot.payments.reading import store
from sui_bot.payments.reading.models import FinancialOrder
from sui_bot.storage.database import Database


class FinancialOrders:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def get(self, order_id: str, customer_ref: str) -> FinancialOrder:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            order = await orders.get(connection, order_id, customer_ref)
            return await store.read(connection, order)

    async def active(self, customer_ref: str) -> FinancialOrder | None:
        customer = orders.CUSTOMER.validate_python(customer_ref)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            order = await orders.active(connection, customer)
            return await store.read(connection, order) if order is not None else None
