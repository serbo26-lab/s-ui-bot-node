"""Semantic fingerprints preserve exact decimals without expanding hostile exponents."""

import hashlib
import json
from datetime import UTC
from decimal import Decimal

import aiosqlite

from sui_bot.integrations.platega.callbacks import CallbackNotice
from sui_bot.payments.inbox.models import CallbackEvent
from sui_bot.storage.timestamps import from_timestamp

MONEY_FIELDS = ("amount", "refund_amount", "refunded_amount", "refundable_amount")


def decimal_key(value: Decimal) -> str:
    if value == 0:
        return "0"
    parts = value.as_tuple()
    digits = "".join(str(item) for item in parts.digits)
    stripped = digits.rstrip("0")
    exponent = int(parts.exponent) + len(digits) - len(stripped)
    return ("-" if parts.sign else "") + stripped + "e" + str(exponent)


def encode(notice: CallbackNotice) -> tuple[str, str]:
    value = CallbackNotice.model_validate(notice)
    data = value.model_dump(mode="json", exclude_none=True)
    for name in MONEY_FIELDS:
        money = getattr(value, name)
        if money is not None:
            data[name] = decimal_key(money)
    if value.next_charge_at is not None:
        data["next_charge_at"] = value.next_charge_at.astimezone(UTC).isoformat()
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return encoded, hashlib.sha256(encoded.encode()).hexdigest()


def decode(row: aiosqlite.Row) -> CallbackEvent:
    encoded = row["event_json"]
    if hashlib.sha256(encoded.encode()).hexdigest() != row["event_hash"]:
        raise RuntimeError("Stored callback event integrity differs")
    notice = CallbackNotice.model_validate_json(encoded)
    if (str(notice.merchant_id), str(notice.subject_id), notice.kind.value) != (
        row["merchant_id"],
        row["subject_id"],
        row["kind"],
    ):
        raise RuntimeError("Stored callback event identity differs")
    return CallbackEvent(row["id"], notice, from_timestamp(row["received_at"]))
