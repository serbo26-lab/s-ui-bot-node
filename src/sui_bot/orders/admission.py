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
        "SELECT id,paid FROM unresolved_service WHERE customer_ref=? AND (? IS NULL OR id!=?) "
        "ORDER BY created_at,id LIMIT 1",
        (customer_ref, excluding, excluding),
    ) as cursor:
        row = await cursor.fetchone()
    if row is not None:
        if row["paid"]:
            raise PaidObligationConflict(row["id"])
        raise ActiveOrderConflict(row["id"])
