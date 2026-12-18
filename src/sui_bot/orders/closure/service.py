"""Actor ownership, unsent proof and hold release share one immediate transaction."""

from datetime import datetime

from sui_bot.orders import store as orders
from sui_bot.orders.closure import store
from sui_bot.orders.closure.models import OrderClosure
from sui_bot.orders.closure.requested import dismiss
from sui_bot.orders.models import OrderUnavailable
from sui_bot.payments import store as payments
from sui_bot.storage.database import Database
from sui_bot.users.store import reference_for_actor


class LocalOrderClosure:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def abandon(self, actor_id: int, order_id: str, *, now: datetime) -> OrderClosure:
        async with self.database.transaction() as connection:
            customer = await reference_for_actor(connection, actor_id)
            if customer is None:
                raise OrderUnavailable()
            order = await orders.get(connection, order_id, customer)
            return await store.abandon(connection, order, actor_id, now)

    async def close_invoice(self, actor_id: int, order_id: str, *, now: datetime) -> None:
        async with self.database.transaction() as connection:
            customer = await reference_for_actor(connection, actor_id)
            if customer is None:
                raise OrderUnavailable()
            order = await orders.get(connection, order_id, customer)
            if await payments.reference(connection, order_id, customer) is not None:
                await dismiss(connection, order, now)
            else:
                await store.abandon(connection, order, actor_id, now)
