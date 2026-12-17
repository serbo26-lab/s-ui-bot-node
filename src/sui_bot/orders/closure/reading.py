"""Historical closure proof stays readable after a later independently paid receipt."""

import aiosqlite

from sui_bot.orders.closure.models import ClosureReason, OrderClosure
from sui_bot.orders.models import Order
from sui_bot.payments import store as payments
from sui_bot.payments.models import matches_reference
from sui_bot.payments.reconciliation import observations
from sui_bot.payments.reconciliation.models import Code
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


async def require_provider_proof(
    connection: aiosqlite.Connection, order: Order, row: aiosqlite.Row
) -> None:
    async with connection.execute(
        "SELECT * FROM platega_reconciliation_reads WHERE id=? AND order_id=?",
        (row["provider_read_id"], order.id),
    ) as cursor:
        proof = await cursor.fetchone()
    if proof is None or row["actor_id"] is not None:
        raise StoredDataError("Stored provider closure has no valid provenance")
    try:
        attempt = observations.decode(proof)
        reference = await payments.reference(connection, order.id, order.customer_ref)
    except ValueError, RuntimeError, OverflowError:
        raise StoredDataError("Stored provider closure proof is invalid") from None
    if (
        reference is None
        or attempt.code != Code.MATCHED
        or attempt.evidence is None
        or attempt.evidence.provider_status != "CANCELED"
        or not matches_reference(reference, attempt.evidence)
        or proof["observed_at"] > row["closed_at"]
    ):
        raise StoredDataError("Stored provider closure differs from its payment")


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
    if row["closed_at"] < to_timestamp(order.created_at):
        raise StoredDataError("Stored order closure is inconsistent")
    if row["reason"] == "not_requested":
        if row["actor_id"] != row["owner_id"]:
            async with connection.execute(
                "SELECT 1 FROM staff_abandonment WHERE order_id=? AND actor_id=? AND approved_at=?",
                (order.id, row["actor_id"], row["closed_at"]),
            ) as cur:
                if not await cur.fetchone():
                    raise StoredDataError("Stored order closure is missing a staff decision")
        if row["provider_read_id"] is not None:
            raise StoredDataError("Stored order closure is inconsistent")
    elif row["reason"] == "provider_canceled":
        await require_provider_proof(connection, order, row)
    else:
        raise StoredDataError("Stored order closure reason is invalid")
    try:
        return OrderClosure(
            order.id,
            row["actor_id"],
            from_timestamp(row["closed_at"]),
            ClosureReason(row["reason"]),
            row["provider_read_id"],
        )
    except OverflowError:
        raise StoredDataError("Stored order closure timestamp is invalid") from None
