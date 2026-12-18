"""Only a current fenced canceled GET can release its matching unpaid hold."""

from datetime import datetime

import aiosqlite

from sui_bot.orders import store as orders
from sui_bot.orders.closure.models import OrderClosure
from sui_bot.orders.closure.reading import read
from sui_bot.payments import store as payments
from sui_bot.payments.models import PaymentReference, PaymentReferenceConflict, matches_reference
from sui_bot.payments.reconciliation import queue
from sui_bot.payments.reconciliation.models import Claim, Code, ReadAttempt
from sui_bot.payments.refunds import blocks_service
from sui_bot.storage.timestamps import to_timestamp


async def close_canceled(
    connection: aiosqlite.Connection,
    selected: Claim,
    reference: PaymentReference,
    attempt: ReadAttempt,
    now: datetime,
) -> OrderClosure | None:
    if attempt.evidence is None or attempt.evidence.provider_status != "CANCELED":
        return None
    if (
        attempt.id != selected.token
        or attempt.code != Code.MATCHED
        or attempt.order_id != reference.order_id
        or not matches_reference(reference, attempt.evidence)
    ):
        raise PaymentReferenceConflict()
    current = await queue.require(connection, selected)
    if current.requested_generation != selected.generation:
        return None
    order = await orders.get(connection, reference.order_id, reference.customer_ref)
    previous = await read(connection, order)
    if previous is not None:
        return previous
    if await payments.receipt(connection, reference) is not None or await blocks_service(
        connection, order.id
    ):
        return None
    await connection.execute(
        "INSERT INTO commercial_order_closures"
        "(order_id,actor_id,reason,closed_at,provider_read_id) "
        "VALUES(?,NULL,'provider_canceled',?,?)",
        (order.id, to_timestamp(now), attempt.id),
    )
    await connection.execute(
        "DELETE FROM commercial_order_holds WHERE order_id=? AND customer_ref=?",
        (order.id, order.customer_ref),
    )
    return await read(connection, order)
