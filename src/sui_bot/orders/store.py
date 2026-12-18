"""Atomic order identity, current action flag and one active hold across all order kinds."""

from datetime import datetime
from uuid import uuid4

import aiosqlite
from pydantic import TypeAdapter

from sui_bot.features import store as features
from sui_bot.features.models import Feature
from sui_bot.integrations.panel.models import Reference
from sui_bot.orders import admission
from sui_bot.orders.codec import decode, encode, parse_snapshot
from sui_bot.orders.models import (
    ActiveOrderConflict,
    Order,
    OrderConflict,
    OrderDisabled,
    OrderKind,
    OrderUnavailable,
    PurchasedSnapshot,
    RequestKey,
)
from sui_bot.restrictions.admission import require_open
from sui_bot.storage.timestamps import to_timestamp

CUSTOMER = TypeAdapter(Reference)
REQUEST = TypeAdapter(RequestKey)
ACTION = {
    OrderKind.PURCHASE: Feature.CATALOG,
    OrderKind.RENEW: Feature.RENEW,
    OrderKind.CHANGE: Feature.CHANGE,
}


async def require_customer(connection: aiosqlite.Connection, customer_ref: str) -> int:
    async with connection.execute(
        "SELECT telegram_id FROM customers WHERE customer_ref=?", (customer_ref,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise OrderUnavailable()
    return int(row[0])


async def active(connection: aiosqlite.Connection, customer_ref: str) -> Order | None:
    async with connection.execute(
        "SELECT o.* FROM commercial_orders o JOIN commercial_order_holds h ON h.order_id=o.id "
        "AND h.customer_ref=o.customer_ref WHERE h.customer_ref=?",
        (customer_ref,),
    ) as cursor:
        row = await cursor.fetchone()
    return decode(row) if row is not None else None


async def get(connection: aiosqlite.Connection, order_id: str, customer_ref: str) -> Order:
    customer = CUSTOMER.validate_python(customer_ref)
    identifier = REQUEST.validate_python(order_id)
    async with connection.execute(
        "SELECT * FROM commercial_orders WHERE id=? AND customer_ref=?", (identifier, customer)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise OrderUnavailable()
    return decode(row)


async def replay(
    connection: aiosqlite.Connection,
    customer_ref: str,
    request_key: str,
    snapshot: PurchasedSnapshot,
) -> Order | None:
    customer = CUSTOMER.validate_python(customer_ref)
    request = REQUEST.validate_python(request_key)
    async with connection.execute(
        "SELECT * FROM commercial_orders WHERE customer_ref=? AND request_key=?",
        (customer, request),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    if row["snapshot_hash"] != encode(snapshot)[1]:
        raise OrderConflict()
    return decode(row)


async def reserve(
    connection: aiosqlite.Connection,
    customer_ref: str,
    request_key: str,
    snapshot: PurchasedSnapshot,
    *,
    now: datetime,
) -> Order:
    customer = CUSTOMER.validate_python(customer_ref)
    request = REQUEST.validate_python(request_key)
    encoded, fingerprint = encode(snapshot)
    purchased = parse_snapshot(encoded)
    telegram_id = await require_customer(connection, customer)
    existing = await replay(connection, customer, request, purchased)
    if existing is not None:
        return existing
    await require_open(connection, telegram_id)
    if not (await features.snapshot(connection)).enabled(ACTION[purchased.kind]):
        raise OrderDisabled()
    pending = await active(connection, customer)
    if pending is not None:
        raise ActiveOrderConflict(pending.id)
    await admission.require_clear(connection, customer)
    order_id = uuid4().hex
    await connection.execute(
        "INSERT INTO commercial_orders(id,customer_ref,request_key,kind,offer_key,period_key,"
        "snapshot_json,snapshot_hash,amount_minor,currency,scale,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            order_id,
            customer,
            request,
            purchased.kind.value,
            purchased.offer_key,
            purchased.period_key,
            encoded,
            fingerprint,
            purchased.charge.amount_minor,
            purchased.terms.currency,
            purchased.terms.scale,
            to_timestamp(now),
        ),
    )
    await connection.execute(
        "INSERT INTO commercial_order_holds(customer_ref,order_id) VALUES(?,?)",
        (customer, order_id),
    )
    async with connection.execute(
        "SELECT * FROM commercial_orders WHERE id=?", (order_id,)
    ) as cursor:
        saved = await cursor.fetchone()
    if saved is None:
        raise RuntimeError("The new order disappeared inside its transaction")
    return decode(saved)
