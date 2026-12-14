"""Transport acceptance does not imply verified money or applied access."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sui_bot.integrations.platega.callbacks import CallbackNotice


class CallbackConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Callback history or reconciliation identity differs")


@dataclass(frozen=True)
class CallbackEvent:
    id: int
    notice: CallbackNotice = field(repr=False)
    received_at: datetime


@dataclass(frozen=True)
class CallbackAcceptance:
    event: CallbackEvent = field(repr=False)
    duplicate: bool


@dataclass(frozen=True)
class ReconciliationSignal:
    merchant_id: UUID = field(repr=False)
    transaction_id: UUID = field(repr=False)
    requested_generation: int
    completed_generation: int
    requested_at: datetime
    latest_event_id: int | None
