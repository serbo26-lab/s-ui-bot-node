"""The caller owns one writer for proof, closure and release of exactly its hold."""

from datetime import datetime

import aiosqlite

from sui_bot.orders.closure.models import OrderClosure, OrderClosureUnsafe
from sui_bot.orders.models import Order
from sui_bot.payments.issuance import store as issuance
from sui_bot.payments.issuance.models import CreationPhase
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


async def read(connection: aiosqlite.Connection, order: Order) -> OrderClosure | None:
    async with connection.execute(
        "SELECT x.*,c.telegram_id AS owner_id FROM commercial_order_closures x "
        "JOIN commercial_orders o ON o.id=x.order_id "
        "JOIN customers c ON c.customer_ref=o.customer_ref "
        "WHERE o.id=? AND o.customer_ref=?",
        (order.id, order.customer_ref),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    if (
        row["actor_id"] != row["owner_id"]
        or row["reason"] != "not_requested"
        or row["closed_at"] < to_timestamp(order.created_at)
    ):
        raise StoredDataError("Stored order closure is inconsistent")
    try:
        return OrderClosure(order.id, row["actor_id"], from_timestamp(row["closed_at"]))
    except OverflowError:
        raise StoredDataError("Stored order closure timestamp is invalid") from None


async def abandon(
    connection: aiosqlite.Connection, order: Order, actor_id: int, now: datetime
) -> OrderClosure:
    previous = await read(connection, order)
    if previous is not None:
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
