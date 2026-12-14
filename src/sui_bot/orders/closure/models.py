"""Local abandonment is distinct from provider finality and verified money."""

from dataclasses import dataclass, field
from datetime import datetime


class OrderClosureUnsafe(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The order cannot be safely closed by the local unpaid path")


@dataclass(frozen=True)
class OrderClosure:
    order_id: str = field(repr=False)
    actor_id: int = field(repr=False)
    closed_at: datetime
