"""Read the same customer-scoped order facts for both profile roles."""

from dataclasses import dataclass
from datetime import UTC, datetime

import aiosqlite

from sui_bot.payments.reading.archive import historical
from sui_bot.quantities import decimal_ratio
from sui_bot.storage.timestamps import to_timestamp


@dataclass(frozen=True)
class Commerce:
    orders: int
    applied: int
    paid_minor: int
    held: bool

    def fields(self) -> dict[str, str]:
        return {
            "orders": str(self.orders),
            "applied": str(self.applied),
            "paid": decimal_ratio(self.paid_minor, 100, 2),
        }


async def commerce(conn: aiosqlite.Connection, actor: int) -> Commerce:
    async with conn.execute(
        "SELECT count(*),count(a.order_id),"
        "coalesce(sum(CASE WHEN p.order_id IS NOT NULL THEN o.amount_minor END),0),"
        "count(h.order_id) "
        "FROM commercial_orders o JOIN customers c ON c.customer_ref=o.customer_ref "
        "LEFT JOIN payment_receipts p ON p.order_id=o.id "
        "LEFT JOIN commercial_order_holds h ON h.order_id=o.id "
        "LEFT JOIN commercial_access_applications a ON o.id=a.order_id "
        "AND a.phase='applied' "
        "WHERE c.telegram_id=?",
        (actor,),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise RuntimeError("Order aggregation returned no result")
    count, applied, paid, held = row
    async for order in historical(conn, until=to_timestamp(datetime.now(UTC)), owner=actor):
        count += 1
        applied += int(order.applied_at is not None)
        paid += order.verified_minor or 0
    return Commerce(count, applied, paid, bool(held))
