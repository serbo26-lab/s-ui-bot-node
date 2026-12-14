"""Validate the frozen request, owner/order correspondence and private stored result."""

import hashlib
import json

import aiosqlite

from sui_bot.integrations.platega.creation import CreatedInvoice, CreateRequest
from sui_bot.orders.codec import decode_snapshot
from sui_bot.payments.issuance.models import CreationIntent, CreationPhase, Uncertainty
from sui_bot.payments.models import reference_payload
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import from_timestamp


def encode(request: CreateRequest) -> tuple[str, bytes, str]:
    value = CreateRequest.model_validate(request)
    encoded = json.dumps(
        value.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return encoded, value.content(), hashlib.sha256(encoded.encode()).hexdigest()


def decode(row: aiosqlite.Row) -> CreationIntent:
    encoded = row["request_json"]
    if hashlib.sha256(encoded.encode()).hexdigest() != row["request_hash"]:
        raise StoredDataError("Stored invoice request integrity differs")
    request = CreateRequest.model_validate_json(encoded)
    purchased = decode_snapshot(row)
    content = row["request_content"]
    if (
        request.content() != content
        or request.amount_minor != purchased.charge.amount_minor
        or request.telegram_id != row["telegram_id"]
        or request.payload != reference_payload(row["order_id"])
    ):
        raise StoredDataError(
            "Stored invoice request does not match its owner, order or wire content"
        )
    phase = CreationPhase(row["phase"])
    invoice = None
    if phase == CreationPhase.ISSUED:
        invoice = CreatedInvoice(
            transaction_id=row["transaction_id"],
            checkout_url=row["checkout_url"],
            status=row["provider_status"],
            expires_in_seconds=row["expires_in_seconds"],
        )
    return CreationIntent(
        order_id=row["order_id"],
        customer_ref=row["customer_ref"],
        request=request,
        content=content,
        phase=phase,
        prepared_at=from_timestamp(row["prepared_at"]),
        started_at=from_timestamp(row["started_at"]) if row["started_at"] is not None else None,
        completed_at=from_timestamp(row["completed_at"])
        if row["completed_at"] is not None
        else None,
        invoice=invoice,
        uncertainty=Uncertainty(row["uncertainty"]) if row["uncertainty"] is not None else None,
    )
