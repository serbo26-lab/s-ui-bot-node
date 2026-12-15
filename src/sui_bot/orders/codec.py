"""Canonical snapshots retain native formatting and exclude mutable transport defaults."""

import hashlib
import json

import aiosqlite
from pydantic import TypeAdapter

from sui_bot.orders.models import Order, PurchasedSnapshot
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import from_timestamp

SNAPSHOT = TypeAdapter(PurchasedSnapshot)


def parse_snapshot(content: str) -> PurchasedSnapshot:
    return SNAPSHOT.validate_json(content)


def encode(snapshot: PurchasedSnapshot) -> tuple[str, str]:
    # Revalidate nested values, including objects supplied through model_copy.
    # Validate primitive Python values before JSON serialization can coerce a
    # copied bool into an integer. Never trust a previously constructed instance.
    value = SNAPSHOT.validate_python(snapshot.model_dump(mode="python"))
    encoded = json.dumps(
        value.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return encoded, hashlib.sha256(encoded.encode()).hexdigest()


def decode_snapshot(row: aiosqlite.Row) -> PurchasedSnapshot:
    encoded = row["snapshot_json"]
    if hashlib.sha256(encoded.encode()).hexdigest() != row["snapshot_hash"]:
        raise StoredDataError("Stored order snapshot integrity differs")
    snapshot = parse_snapshot(encoded)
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
