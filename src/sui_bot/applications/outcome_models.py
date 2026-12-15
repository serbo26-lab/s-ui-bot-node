"""Technical application proof is independent of money and physical delivery."""

from dataclasses import dataclass, field
from datetime import datetime

from sui_bot.integrations.panel.command_results import CommandResult


@dataclass(frozen=True)
class ApplicationOutcome:
    order_id: str = field(repr=False)
    result: CommandResult = field(repr=False)
    observed_at: datetime
    settled_at: datetime | None
    financial_review: bool


class ApplicationFundingReview(RuntimeError):
    def __init__(self) -> None:
        super().__init__("A later checked provider state requires financial review")
