"""Caller-owned SQL transactions prepare, claim and record a single external attempt."""

from datetime import datetime

import aiosqlite

from sui_bot.features import store as features
from sui_bot.integrations.platega.creation import CreatedInvoice, CreateRequest
from sui_bot.integrations.platega.models import identifier
from sui_bot.orders import admission
from sui_bot.orders import store as orders
from sui_bot.orders.models import OrderDisabled
from sui_bot.payments import store as payments
from sui_bot.payments.issuance import codec
from sui_bot.payments.issuance.models import (
    CreationClaim,
    CreationIntent,
    CreationPhase,
    InvoiceConflict,
    InvoiceParameters,
    InvoiceUnavailable,
    Uncertainty,
)
from sui_bot.payments.models import reference_payload
from sui_bot.restrictions.admission import require_open
from sui_bot.storage.timestamps import to_timestamp

SELECT = (
    "SELECT i.*,o.customer_ref,o.amount_minor,o.snapshot_json,o.snapshot_hash,o.kind,"
    "o.offer_key,o.period_key,o.currency,o.scale,c.telegram_id FROM invoice_creation_intents i "
    "JOIN commercial_orders o ON o.id=i.order_id JOIN customers c ON c.customer_ref=o.customer_ref "
    "WHERE i.order_id=? AND o.customer_ref=?"
)


async def load(
    connection: aiosqlite.Connection, order_id: str, customer_ref: str
) -> CreationIntent | None:
    order = orders.REQUEST.validate_python(order_id)
    customer = orders.CUSTOMER.validate_python(customer_ref)
    async with connection.execute(SELECT, (order, customer)) as cursor:
        row = await cursor.fetchone()
    return codec.decode(row) if row is not None else None


async def require(
    connection: aiosqlite.Connection, order_id: str, customer_ref: str
) -> CreationIntent:
    value = await load(connection, order_id, customer_ref)
    if value is None:
        raise InvoiceUnavailable()
    return value


async def unbound_active(
    connection: aiosqlite.Connection, order_id: str, customer_ref: str
) -> None:
    pending = await orders.active(connection, customer_ref)
    if pending and pending.snapshot.schema_version == 2:
        async with connection.execute(
            "SELECT 1 FROM manual_fulfillments WHERE order_id=?", (order_id,)
        ) as cursor:
            if await cursor.fetchone():
                raise InvoiceUnavailable()
    if pending is None or pending.id != order_id or pending.snapshot.charge.amount_minor <= 0:
        raise InvoiceUnavailable()
    if await payments.reference(connection, order_id, customer_ref) is not None:
        raise InvoiceConflict()
    await admission.require_clear(connection, customer_ref, excluding=order_id)


async def prepare(
    connection: aiosqlite.Connection,
    order_id: str,
    customer_ref: str,
    parameters: InvoiceParameters,
    now: datetime,
) -> CreationIntent:
    previous = await load(connection, order_id, customer_ref)
    if previous is not None:
        expected = previous.request.model_copy(
            update={
                "merchant_id": parameters.merchant_id,
                "description": parameters.description,
                "return_url": parameters.return_url,
                "failed_url": parameters.failed_url,
            }
        )
        if CreateRequest.model_validate(expected) != previous.request:
            raise InvoiceConflict()
        return previous
    order = orders.REQUEST.validate_python(order_id)
    customer = orders.CUSTOMER.validate_python(customer_ref)
    await unbound_active(connection, order, customer)
    async with connection.execute(
        "SELECT o.amount_minor,c.telegram_id FROM commercial_orders o JOIN customers c "
        "ON c.customer_ref=o.customer_ref WHERE o.id=? AND o.customer_ref=?",
        (order, customer),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise InvoiceUnavailable()
    request = CreateRequest(
        merchant_id=identifier(parameters.merchant_id),
        telegram_id=row["telegram_id"],
        amount_minor=row["amount_minor"],
        payload=reference_payload(order),
        description=parameters.description,
        return_url=parameters.return_url,
        failed_url=parameters.failed_url,
    )
    encoded, content, fingerprint = codec.encode(request)
    await connection.execute(
        "INSERT INTO invoice_creation_intents(order_id,request_schema,request_json,request_content,"
        "request_hash,phase,prepared_at) VALUES(?,1,?,?,?,'prepared',?)",
        (order, encoded, content, fingerprint, to_timestamp(now)),
    )
    return await require(connection, order, customer)


async def claim(
    connection: aiosqlite.Connection, order_id: str, customer_ref: str, now: datetime
) -> CreationClaim:
    intent = await require(connection, order_id, customer_ref)
    if intent.phase != CreationPhase.PREPARED:
        return CreationClaim(intent, False)
    await require_open(connection, intent.request.telegram_id)
    await unbound_active(connection, order_id, customer_ref)
    async with connection.execute(
        "SELECT kind FROM commercial_orders WHERE id=?", (order_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None or not (await features.snapshot(connection)).enabled(orders.ACTION[row["kind"]]):
        raise OrderDisabled()
    await connection.execute(
        "UPDATE invoice_creation_intents SET phase='requested',started_at=MAX(prepared_at,?) "
        "WHERE order_id=? AND phase='prepared'",
        (to_timestamp(now), order_id),
    )
    return CreationClaim(await require(connection, order_id, customer_ref), True)


async def unknown(
    connection: aiosqlite.Connection,
    order_id: str,
    customer_ref: str,
    reason: Uncertainty,
) -> CreationIntent:
    value = await require(connection, order_id, customer_ref)
    if value.phase == CreationPhase.REQUESTED:
        await connection.execute(
            "UPDATE invoice_creation_intents SET phase='unknown',uncertainty=? WHERE order_id=?",
            (Uncertainty(reason).value, order_id),
        )
    return await require(connection, order_id, customer_ref)


async def complete(
    connection: aiosqlite.Connection,
    order_id: str,
    customer_ref: str,
    invoice: CreatedInvoice,
    now: datetime,
) -> CreationIntent:
    result = CreatedInvoice.model_validate(invoice)
    intent = await require(connection, order_id, customer_ref)
    if intent.phase == CreationPhase.ISSUED:
        if intent.invoice != result:
            raise InvoiceConflict()
        return intent
    if intent.phase != CreationPhase.REQUESTED:
        raise InvoiceUnavailable()
    await payments.register(
        connection, order_id, customer_ref, result.transaction_id, intent.request.merchant_id, now
    )
    await connection.execute(
        "UPDATE invoice_creation_intents SET phase='issued',uncertainty=NULL,transaction_id=?,"
        "checkout_url=?,provider_status=?,expires_in_seconds=?,completed_at=MAX(started_at,?) "
        "WHERE order_id=?",
        (
            str(result.transaction_id),
            result.checkout_url.get_secret_value(),
            result.status,
            result.expires_in_seconds,
            to_timestamp(now),
            order_id,
        ),
    )
    return await require(connection, order_id, customer_ref)
