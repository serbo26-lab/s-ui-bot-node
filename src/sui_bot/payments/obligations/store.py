"""Read a receipt-bound application identity without asserting fulfilment."""

import aiosqlite

from sui_bot.orders.models import Order
from sui_bot.payments.models import PaymentReceipt
from sui_bot.payments.obligations.models import PaidObligation
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


async def read(
    connection: aiosqlite.Connection, order: Order, receipt: PaymentReceipt | None
) -> PaidObligation | None:
    async with connection.execute(
        "SELECT * FROM paid_order_obligations WHERE order_id=?", (order.id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        if receipt is not None:
            raise StoredDataError("Verified money has no durable application obligation")
        return None
    if (
        receipt is None
        or row["operation_id"] != order.id
        or row["created_at"] != to_timestamp(receipt.verified_at)
    ):
        raise StoredDataError("Stored paid obligation differs from its verified receipt")
    return PaidObligation(order.id, row["operation_id"], from_timestamp(row["created_at"]))
