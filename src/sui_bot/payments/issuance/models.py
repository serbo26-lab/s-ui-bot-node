"""Requested or uncertain creation is never permission to send another request."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from sui_bot.integrations.platega.creation import CreatedInvoice, CreateRequest


class CreationPhase(StrEnum):
    PREPARED = "prepared"
    REQUESTED = "requested"
    UNKNOWN = "unknown"
    ISSUED = "issued"


class Uncertainty(StrEnum):
    PROVIDER = "provider_error"
    LOCAL_COMMIT = "local_commit_error"


class InvoiceUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The invoice creation intent is unavailable")


class InvoiceConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Invoice creation has different immutable request or result values")


class CreationUncertain(RuntimeError):
    def __init__(self) -> None:
        super().__init__(
            "The existing create attempt requires reconciliation before further action"
        )


@dataclass(frozen=True)
class InvoiceParameters:
    merchant_id: UUID | str = field(repr=False)
    description: str = field(repr=False)
    return_url: str = field(repr=False)
    failed_url: str = field(repr=False)


class InvoiceCreator(Protocol):
    async def create(self, request: CreateRequest, *, content: bytes) -> CreatedInvoice: ...


@dataclass(frozen=True)
class CreationIntent:
    order_id: str = field(repr=False)
    customer_ref: str = field(repr=False)
    request: CreateRequest = field(repr=False)
    content: bytes = field(repr=False)
    phase: CreationPhase
    prepared_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    invoice: CreatedInvoice | None = field(repr=False)
    uncertainty: Uncertainty | None


@dataclass(frozen=True)
class CreationClaim:
    intent: CreationIntent = field(repr=False)
    send: bool
