"""Owner-bound invoice lookup and atomic append of independently verified money."""

from datetime import datetime
from uuid import UUID

import aiosqlite

from sui_bot.integrations.platega.models import ExpectedPayment, VerifiedPayment, identifier
from sui_bot.orders import store as orders
from sui_bot.orders.codec import decode_snapshot
from sui_bot.payments.models import (
    PaymentReceipt,
    PaymentReference,
    PaymentReferenceConflict,
    PaymentUnavailable,
    matches_reference,
    reference_payload,
)
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import from_timestamp, to_timestamp

REFERENCE_SELECT = (
    "SELECT r.*,o.customer_ref,o.amount_minor,o.snapshot_json,o.snapshot_hash,o.kind,"
    "o.offer_key,o.period_key,o.currency,o.scale FROM payment_references r "
    "JOIN commercial_orders o ON o.id=r.order_id WHERE r.order_id=? AND o.customer_ref=?"
)


def reference_row(row: aiosqlite.Row) -> PaymentReference:
    purchased = decode_snapshot(row)
    return PaymentReference(
        order_id=row["order_id"],
        customer_ref=row["customer_ref"],
        expected=ExpectedPayment(
            transaction_id=row["transaction_id"],
            merchant_id=row["merchant_id"],
            payload=row["payload"],
            amount_minor=purchased.charge.amount_minor,
        ),
        created_at=from_timestamp(row["created_at"]),
    )


async def reference(
    connection: aiosqlite.Connection, order_id: str, customer_ref: str
) -> PaymentReference | None:
    order, customer = (
        orders.REQUEST.validate_python(order_id),
        orders.CUSTOMER.validate_python(customer_ref),
    )
    async with connection.execute(REFERENCE_SELECT, (order, customer)) as cursor:
        row = await cursor.fetchone()
    return reference_row(row) if row is not None else None


async def by_transaction(
    connection: aiosqlite.Connection, merchant_id: UUID, transaction_id: UUID
) -> PaymentReference | None:
    async with connection.execute(
        "SELECT r.order_id,o.customer_ref FROM payment_references r "
        "JOIN commercial_orders o ON o.id=r.order_id WHERE r.merchant_id=? AND r.transaction_id=?",
        (str(identifier(merchant_id)), str(identifier(transaction_id))),
    ) as cursor:
        row = await cursor.fetchone()
    return await reference(connection, row["order_id"], row["customer_ref"]) if row else None


async def register(
    connection: aiosqlite.Connection,
    order_id: str,
    customer_ref: str,
    transaction_id: UUID | str,
    merchant_id: UUID | str,
    now: datetime,
) -> PaymentReference:
    order, customer = (
        orders.REQUEST.validate_python(order_id),
        orders.CUSTOMER.validate_python(customer_ref),
    )
    transaction, merchant = identifier(transaction_id), identifier(merchant_id)
    previous = await reference(connection, order, customer)
    if previous is not None:
        if (previous.expected.transaction_id, previous.expected.merchant_id) != (
            transaction,
            merchant,
        ):
            raise PaymentReferenceConflict()
        return previous
    pending = await orders.active(connection, customer)
    if pending is None or pending.id != order or pending.snapshot.charge.amount_minor <= 0:
        raise PaymentUnavailable()
    try:
        await connection.execute(
            "INSERT INTO payment_references(order_id,provider,transaction_id,merchant_id,payload,"
            "created_at) VALUES(?,'platega',?,?,?,?)",
            (order, str(transaction), str(merchant), reference_payload(order), to_timestamp(now)),
        )
    except aiosqlite.IntegrityError:
        raise PaymentReferenceConflict() from None
    saved = await reference(connection, order, customer)
    if saved is None:
        raise RuntimeError("The payment reference disappeared inside its transaction")
    return saved


async def receipt(
    connection: aiosqlite.Connection, selected: PaymentReference
) -> PaymentReceipt | None:
    async with connection.execute(
        "SELECT * FROM payment_receipts WHERE order_id=?", (selected.order_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    evidence = VerifiedPayment(
        transaction_id=selected.expected.transaction_id,
        merchant_id=selected.expected.merchant_id,
        payload=selected.expected.payload,
        order_amount_minor=row["order_amount_minor"],
        received_amount_minor=row["received_amount_minor"],
        customer_fee_minor=row["customer_fee_minor"],
        rounding_minor=row["rounding_minor"],
    )
    if evidence.order_amount_minor != selected.expected.amount_minor:
        raise StoredDataError("Stored payment amount differs from its immutable order")
    return PaymentReceipt(selected, evidence, from_timestamp(row["verified_at"]))


async def record(
    connection: aiosqlite.Connection,
    selected: PaymentReference,
    evidence: VerifiedPayment,
    now: datetime,
) -> PaymentReceipt:
    evidence = VerifiedPayment.model_validate(evidence)
    if not matches_reference(selected, evidence):
        raise PaymentReferenceConflict()
    previous = await receipt(connection, selected)
    if previous is not None:
        if previous.evidence != evidence:
            raise PaymentReferenceConflict()
        return previous
    await connection.execute(
        "INSERT INTO payment_receipts(order_id,order_amount_minor,received_amount_minor,"
        "customer_fee_minor,rounding_minor,verified_at) VALUES(?,?,?,?,?,?)",
        (
            selected.order_id,
            evidence.order_amount_minor,
            evidence.received_amount_minor,
            evidence.customer_fee_minor,
            evidence.rounding_minor,
            to_timestamp(now),
        ),
    )
    return PaymentReceipt(selected, evidence, now)
