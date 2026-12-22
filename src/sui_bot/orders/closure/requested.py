"""Release the local hold and retain the reference for late settlement."""

from datetime import datetime

import aiosqlite

from sui_bot.orders.closure.models import OrderClosureUnsafe
from sui_bot.orders.models import Order
from sui_bot.storage.timestamps import to_timestamp

SCHEMA = (
    """CREATE TABLE invoice_dismissals(
        order_id TEXT PRIMARY KEY REFERENCES payment_references(order_id),
        requested_at INTEGER NOT NULL
    ) STRICT""",
    *(
        f"""CREATE TRIGGER invoice_dismissals_no_{action} BEFORE {action} ON invoice_dismissals
            BEGIN SELECT RAISE(ABORT,'Preserve the invoice dismissal'); END"""
        for action in ("update", "delete")
    ),
)


async def dismiss(connection: aiosqlite.Connection, order: Order, now: datetime) -> None:
    from sui_bot.payments.reading.store import read

    current = await read(connection, order)
    if current.dismissed or current.settlement_review or current.adjustment:
        raise OrderClosureUnsafe()
    async with connection.execute(
        "INSERT INTO invoice_dismissals(order_id,requested_at) "
        "SELECT r.order_id,? FROM payment_references r "
        "JOIN commercial_order_holds h ON h.order_id=r.order_id "
        "LEFT JOIN service_authorizations s ON s.order_id=r.order_id "
        "LEFT JOIN commercial_order_closures x ON x.order_id=r.order_id "
        "WHERE r.order_id=? AND h.customer_ref=? AND s.order_id IS NULL AND x.order_id IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM payment_receipts p WHERE p.order_id=r.order_id) "
        "ON CONFLICT(order_id) DO NOTHING RETURNING order_id",
        (to_timestamp(now), order.id, order.customer_ref),
    ) as cur:
        if await cur.fetchone() is None:
            raise OrderClosureUnsafe()
    await connection.execute(
        "DELETE FROM commercial_order_holds WHERE order_id=? AND customer_ref=?",
        (order.id, order.customer_ref),
    )
