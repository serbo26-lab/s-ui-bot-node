"""Decode JSON numbers losslessly and reject ambiguous identities or duplicate keys."""

import json
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.integrations.platega.models import Transaction, identifier

MAX_RESPONSE_BYTES = 64 * 1024


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member")
        result[key] = value
    return result


def _constant(value: str) -> None:
    raise ValueError("Non-finite JSON number")


def merchant_identity(data: dict[str, Any]) -> UUID:
    merchant = identifier(data["merchantId"] if "merchantId" in data else data["mechantId"])
    if "merchantId" in data and "mechantId" in data and merchant != identifier(data["mechantId"]):
        raise ValueError("Ambiguous merchant identity")
    return merchant


def decode_object(content: bytes | bytearray) -> dict[str, Any]:
    if len(content) > MAX_RESPONSE_BYTES:
        raise PlategaError("response_too_large")
    try:
        data = json.loads(
            content, parse_float=Decimal, parse_constant=_constant, object_pairs_hook=_object
        )
        if not isinstance(data, dict):
            raise ValueError("A provider object is required")
        return data
    except ValueError, KeyError, TypeError, RecursionError, ValidationError:
        raise PlategaError("protocol_error") from None


def decode_transaction(content: bytes | bytearray) -> Transaction:
    data = decode_object(content)
    try:
        return _transaction(data)
    except ValueError, KeyError, TypeError, ValidationError:
        raise PlategaError("protocol_error") from None


def _transaction(data: Any) -> Transaction:
    if not isinstance(data, dict) or not isinstance(data.get("paymentDetails"), dict):
        raise ValueError("A transaction with payment details is required")
    merchant = merchant_identity(data)
    details = data["paymentDetails"]
    return Transaction(
        id=data["id"],
        merchant_id=merchant,
        payload=data["payload"],
        status=data["status"],
        currency=details["currency"],
        amount=details["amount"],
        commission=data.get("comission"),
        commission_type=data.get("comissionType"),
        payment_method=data.get("paymentMethod"),
        paid_amount=data.get("paidAmount"),
        pending_amount=data.get("pendingAmount"),
        refunded_amount=data.get("refundedAmount"),
    )
