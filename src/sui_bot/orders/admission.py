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
        "LEFT JOIN service_corrections r ON r.order_id=o.id "
        "LEFT JOIN service_fences p ON p.order_id=o.id "
        "LEFT JOIN commercial_order_closures c ON c.order_id=o.id "
        "LEFT JOIN commercial_access_applications a ON a.order_id=o.id AND a.phase='applied' "
        "WHERE o.customer_ref=? AND (? IS NULL OR o.id!=?) "
        "AND (r.phase='claimed' OR (a.order_id IS NULL "
        "AND (p.order_id IS NOT NULL OR c.order_id IS NULL))) "
        "ORDER BY o.created_at,o.id LIMIT 1",
        (customer_ref, excluding, excluding),
    ) as cursor:
        row = await cursor.fetchone()
    if row is not None:
        if row["paid"]:
            raise PaidObligationConflict(row["id"])
        raise ActiveOrderConflict(row["id"])
