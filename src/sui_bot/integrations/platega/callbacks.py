"""Authenticated callback hints are not independently verified payment evidence."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, Field, ValidationError, field_validator

from sui_bot.identifiers import SQLITE_INTEGER_MAX
from sui_bot.integrations.platega.client import authenticate_callback
from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.integrations.platega.models import Money, Value, decimal_value, identifier
from sui_bot.integrations.platega.settings import Credentials
from sui_bot.integrations.platega.wire import decode_object, merchant_identity


class CallbackKind(StrEnum):
    TRANSACTION = "transaction"
    SUBSCRIPTION = "subscription"


class CallbackNotice(Value):
    merchant_id: UUID = Field(repr=False)
    subject_id: UUID = Field(repr=False)
    status: str = Field(strict=True, pattern=r"^[A-Z][A-Z0-9_]{0,63}$", repr=False)
    amount: Money = Field(repr=False)
    currency: str = Field(strict=True, min_length=1, max_length=8, repr=False)
    payment_method: int | None = Field(
        default=None, strict=True, ge=0, le=SQLITE_INTEGER_MAX, repr=False
    )
    payload: str | None = Field(default=None, strict=True, max_length=256, repr=False)
    subscription_id: UUID | None = Field(default=None, repr=False)
    payment_link_id: UUID | None = Field(default=None, repr=False)
    next_charge_at: AwareDatetime | None = Field(default=None, repr=False)
    is_trial: bool | None = Field(default=None, strict=True, repr=False)
    refund_id: UUID | None = Field(default=None, repr=False)
    refund_amount: Money | None = Field(default=None, repr=False)
    refunded_amount: Money | None = Field(default=None, repr=False)
    refundable_amount: Money | None = Field(default=None, repr=False)
    refund_status: str | None = Field(
        default=None, strict=True, min_length=1, max_length=64, repr=False
    )

    _identity = field_validator("merchant_id", "subject_id", mode="before")(identifier)

    @field_validator("payload", "currency", "refund_status")
    @classmethod
    def unicode_text(cls, value: str | None) -> str | None:
        if value is not None:
            value.encode("utf-8")
        return value

    @field_validator("subscription_id", "payment_link_id", "refund_id", mode="before")
    @classmethod
    def optional_identifier(cls, value: Any) -> UUID | None:
        return None if value is None else identifier(value)

    @field_validator(
        "amount", "refund_amount", "refunded_amount", "refundable_amount", mode="before"
    )
    @classmethod
    def exact_amount(cls, value: Any) -> Any:
        return None if value is None else decimal_value(value)

    @field_validator("next_charge_at", mode="before")
    @classmethod
    def explicit_datetime(cls, value: Any) -> datetime | None:
        if value is None or isinstance(value, datetime):
            return value
        if not isinstance(value, str):
            raise ValueError("An ISO callback timestamp is required")
        return datetime.fromisoformat(value)

    @property
    def kind(self) -> CallbackKind:
        # A subscription-status UUID is not a payment transaction UUID.
        return (
            CallbackKind.SUBSCRIPTION
            if self.status.startswith("SUBSCRIPTION_")
            else CallbackKind.TRANSACTION
        )


OPTIONAL_FIELDS = {
    "payment_method": "paymentMethod",
    "payload": "payload",
    "subscription_id": "subscriptionId",
    "payment_link_id": "paymentLinkId",
    "next_charge_at": "nextChargeAt",
    "is_trial": "isTrial",
    "refund_id": "refundId",
    "refund_amount": "refundAmount",
    "refunded_amount": "refundedAmount",
    "refundable_amount": "refundableAmount",
    "refund_status": "refundStatus",
}


def decode_callback(
    credentials: Credentials,
    merchant_header: str | None,
    secret_header: str | None,
    content: bytes | bytearray,
) -> CallbackNotice:
    if (
        not isinstance(merchant_header, str)
        or not isinstance(secret_header, str)
        or not authenticate_callback(credentials, merchant_header, secret_header)
    ):
        raise PlategaError("callback_unauthorized")
    data = decode_object(content)
    try:
        if ("merchantId" in data or "mechantId" in data) and (
            merchant_identity(data) != credentials.merchant_id
        ):
            raise ValueError("Callback account differs")
        return CallbackNotice(
            merchant_id=credentials.merchant_id,
            subject_id=data["id"],
            status=data["status"],
            amount=data["amount"],
            currency=data["currency"],
            **{name: data[wire] for name, wire in OPTIONAL_FIELDS.items() if wire in data},
        )
    except ValueError, KeyError, TypeError, ValidationError:
        raise PlategaError("callback_protocol_error") from None
