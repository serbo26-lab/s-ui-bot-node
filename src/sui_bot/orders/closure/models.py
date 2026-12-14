"""Local abandonment is distinct from provider finality and verified money."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class OrderClosureUnsafe(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The order cannot be safely closed by the local unpaid path")


class ClosureReason(StrEnum):
    NOT_REQUESTED = "not_requested"
    PROVIDER_CANCELED = "provider_canceled"


@dataclass(frozen=True)
class OrderClosure:
    order_id: str = field(repr=False)
    actor_id: int | None = field(repr=False)
    closed_at: datetime
    reason: ClosureReason = ClosureReason.NOT_REQUESTED
    provider_read_id: str | None = field(default=None, repr=False)
