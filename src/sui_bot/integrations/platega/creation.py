"""A deterministic invoice contract; no provider create request is sent by this module."""

import json
import re
from typing import Any
from uuid import UUID

from pydantic import Field, SecretStr, ValidationError, field_validator

from sui_bot.identifiers import SQLITE_INTEGER_MAX, Positive
from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.integrations.platega.models import Minor, Payload, Value, identifier
from sui_bot.integrations.platega.wire import decode_object, merchant_identity
from sui_bot.integrations.urls import https_url


def checkout_url(value: str) -> str:
    normalized = str(https_url(value))
    if len(normalized) > 2048:
        raise ValueError("Provider URL exceeds the native button budget")
    return normalized


class CreateRequest(Value):
    merchant_id: UUID = Field(repr=False)
    telegram_id: Positive = Field(repr=False)
    amount_minor: Minor
    payload: Payload = Field(repr=False)
    description: str = Field(strict=True, min_length=1, max_length=1000, repr=False)
    return_url: str = Field(strict=True, repr=False)
    failed_url: str = Field(strict=True, repr=False)

    _merchant = field_validator("merchant_id", mode="before")(identifier)
    _urls = field_validator("return_url", "failed_url")(checkout_url)

    @field_validator("description")
    @classmethod
    def nonempty_description(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A rendered description is required")
        return value

    def content(self) -> bytes:
        value = CreateRequest.model_validate(self)
        fields = {
            "description": value.description,
            "return": value.return_url,
            "failedUrl": value.failed_url,
            "payload": value.payload,
            "metadata": {
                "userId": str(value.telegram_id),
                "user_email": f"{value.telegram_id}@telegram.org",
            },
        }
        # Emit the bounded integer-derived decimal as a JSON number, never a binary float
        # or a quoted amount. All arbitrary strings still pass through the JSON encoder.
        amount = f"{value.amount_minor // 100}.{value.amount_minor % 100:02d}"
        tail = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return ('{"paymentDetails":{"amount":' + amount + ',"currency":"RUB"},' + tail[1:]).encode()


class CreatedInvoice(Value):
    transaction_id: UUID = Field(repr=False)
    checkout_url: SecretStr
    status: str = Field(strict=True, min_length=1, max_length=64)
    expires_in_seconds: int | None = Field(default=None, strict=True, ge=0, le=SQLITE_INTEGER_MAX)

    _transaction = field_validator("transaction_id", mode="before")(identifier)

    @field_validator("checkout_url", mode="before")
    @classmethod
    def valid_checkout(cls, value: Any) -> SecretStr:
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if not isinstance(value, str):
            raise ValueError("An HTTPS checkout URL is required")
        return SecretStr(checkout_url(value))


def _duration(value: Any) -> int | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    match = re.fullmatch(
        r"(?:(\d{1,9})\.)?(\d{1,2}):([0-5]\d):([0-5]\d)(?:\.\d{1,7})?", value, re.ASCII
    )
    if match is None:
        return None
    days, hours, minutes, seconds = (int(item or "0") for item in match.groups())
    if match.group(1) is not None and hours >= 24:
        return None
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def decode_invoice(
    content: bytes | bytearray, *, expected_merchant: UUID | None = None
) -> CreatedInvoice:
    data = decode_object(content)
    try:
        claims = {
            key: data[key] for key in ("merchantId", "mechantId") if data.get(key) is not None
        }
        if claims:
            merchant = merchant_identity(claims)
            if expected_merchant is not None and merchant != expected_merchant:
                raise PlategaError("merchant_mismatch")
        url = data["url"] if "url" in data else data["redirect"]
        if "url" in data and "redirect" in data and url != data["redirect"]:
            raise ValueError("Ambiguous checkout URL")
        return CreatedInvoice(
            transaction_id=data["transactionId"],
            checkout_url=url,
            status=data["status"],
            expires_in_seconds=_duration(data.get("expiresIn")),
        )
    except ValueError, KeyError, TypeError, ValidationError:
        raise PlategaError("protocol_error") from None
