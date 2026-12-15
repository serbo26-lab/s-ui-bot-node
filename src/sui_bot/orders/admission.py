"""Global order admission uses durable history, not missing-hold inference."""

import aiosqlite

from sui_bot.orders.models import ActiveOrderConflict
from sui_bot.payments.obligations.models import PaidObligationConflict


async def require_clear(
    connection: aiosqlite.Connection, customer_ref: str, *, excluding: str | None = None
) -> None:
    async with connection.execute(
        "SELECT 1 FROM commercial_orders WHERE customer_ref=? AND (? IS NULL OR id!=?) LIMIT 1",
        (customer_ref, excluding, excluding),
    ) as cursor:
        if await cursor.fetchone() is None:
            return
    async with connection.execute(
        "SELECT o.id,p.order_id IS NOT NULL AS paid FROM commercial_orders o "
        "LEFT JOIN payment_receipts p ON p.order_id=o.id "
        "LEFT JOIN commercial_order_closures c ON c.order_id=o.id "
        "LEFT JOIN paid_application_settlements s ON s.order_id=o.id "
        "WHERE o.customer_ref=? AND (? IS NULL OR o.id!=?) "
        "AND ((p.order_id IS NOT NULL AND (s.order_id IS NULL OR EXISTS ("
        "SELECT 1 FROM paid_application_financial_conflicts f WHERE f.order_id=o.id))) "
        "OR (p.order_id IS NULL AND c.order_id IS NULL)) "
        "ORDER BY o.created_at,o.id LIMIT 1",
        (customer_ref, excluding, excluding),
    ) as cursor:
        row = await cursor.fetchone()
    if row is not None:
        if row["paid"]:
            raise PaidObligationConflict(row["id"])
        raise ActiveOrderConflict(row["id"])
