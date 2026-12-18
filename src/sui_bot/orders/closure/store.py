"""The caller owns one writer for proof, closure and release of exactly its hold."""

from datetime import datetime

import aiosqlite

from sui_bot.orders.closure.models import OrderClosure, OrderClosureUnsafe
from sui_bot.orders.closure.reading import read as read
from sui_bot.orders.models import Order
from sui_bot.payments.issuance import store as issuance
from sui_bot.payments.issuance.models import CreationPhase
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


async def abandon(
    connection: aiosqlite.Connection, order: Order, actor_id: int, now: datetime
) -> OrderClosure:
    if order and order.snapshot.schema_version == 2:
        async with connection.execute(
            "SELECT 1 FROM manual_fulfillments WHERE order_id=?", (order.id,)
        ) as cursor:
            if await cursor.fetchone():
                raise OrderClosureUnsafe()
    previous = await read(connection, order)
    if previous is not None:
        if previous.reason != "not_requested":
            raise OrderClosureUnsafe()
        return previous
    stamp = to_timestamp(now)
    if stamp < to_timestamp(order.created_at):
        raise ValueError("An order cannot be closed before its creation")
    async with connection.execute(
        "SELECT 1 FROM commercial_order_holds WHERE order_id=? AND customer_ref=?",
        (order.id, order.customer_ref),
    ) as cursor:
        held = await cursor.fetchone() is not None
    async with connection.execute(
        "SELECT 1 FROM payment_references WHERE order_id=?", (order.id,)
    ) as cursor:
        referenced = await cursor.fetchone() is not None
    intent = await issuance.load(connection, order.id, order.customer_ref)
    if (
        not held
        or referenced
        or order.snapshot.charge.amount_minor <= 0
        or (intent is not None and intent.phase != CreationPhase.PREPARED)
    ):
        raise OrderClosureUnsafe()
    await connection.execute(
        "INSERT INTO commercial_order_closures(order_id,actor_id,reason,closed_at) "
        "VALUES(?,?,'not_requested',?)",
        (order.id, actor_id, stamp),
    )
    await connection.execute(
        "DELETE FROM commercial_order_holds WHERE order_id=? AND customer_ref=?",
        (order.id, order.customer_ref),
    )
    return OrderClosure(order.id, actor_id, from_timestamp(stamp))
