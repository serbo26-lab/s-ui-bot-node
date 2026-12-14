"""Canonical snapshots retain native formatting and exclude mutable transport defaults."""

import hashlib
import json

import aiosqlite

from sui_bot.orders.models import Order, OrderSnapshot
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import from_timestamp


def encode(snapshot: OrderSnapshot) -> tuple[str, str]:
    # Revalidate nested values, including objects supplied through model_copy.
    value = OrderSnapshot.model_validate_json(snapshot.model_dump_json())
    encoded = json.dumps(
        value.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return encoded, hashlib.sha256(encoded.encode()).hexdigest()


def decode_snapshot(row: aiosqlite.Row) -> OrderSnapshot:
    encoded = row["snapshot_json"]
    if hashlib.sha256(encoded.encode()).hexdigest() != row["snapshot_hash"]:
        raise StoredDataError("Stored order snapshot integrity differs")
    snapshot = OrderSnapshot.model_validate_json(encoded)
    if (
        snapshot.kind != row["kind"]
        or snapshot.offer_key != row["offer_key"]
        or snapshot.period_key != row["period_key"]
        or snapshot.charge.amount_minor != row["amount_minor"]
        or snapshot.terms.currency != row["currency"]
        or snapshot.terms.scale != row["scale"]
    ):
        raise StoredDataError("Stored order snapshot columns differ")
    return snapshot


def decode(row: aiosqlite.Row) -> Order:
    snapshot = decode_snapshot(row)
    return Order(
        row["id"],
        row["customer_ref"],
        row["request_key"],
        snapshot,
        from_timestamp(row["created_at"]),
    )
