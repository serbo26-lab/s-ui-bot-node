"""An application identity does not assert that the panel has applied access."""

from dataclasses import dataclass, field
from datetime import datetime

from sui_bot.orders.models import ActiveOrderConflict


class PaidObligationConflict(ActiveOrderConflict):
    """Existing paid rights must be resolved before another invoice is authorized."""


@dataclass(frozen=True)
class PaidObligation:
    order_id: str = field(repr=False)
    operation_id: str = field(repr=False)
    created_at: datetime
