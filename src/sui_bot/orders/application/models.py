"""The application phase records panel delivery separately from money."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sui_bot.integrations.panel.native.changes import ExistingEdit
from sui_bot.integrations.panel.native.creation import NewClient
from sui_bot.integrations.panel.native.trial_conversion import TrialConversion
from sui_bot.orders.application.edits import Outcome


class ApplicationUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Paid access application needs a current native target")


class ApplicationPhase(StrEnum):
    CLAIMED = "claimed"
    NEEDS_REVIEW = "needs_review"
    APPLIED = "applied"


@dataclass(frozen=True)
class Application:
    order_id: str = field(repr=False)
    panel_key: str
    target: NewClient | ExistingEdit = field(repr=False)
    claimed_at: datetime
    phase: ApplicationPhase
    client_id: int | None = field(repr=False)
    observed_at: datetime | None
    conversion: TrialConversion | None = field(repr=False)
    edit_outcome: Outcome | None = None

    @property
    def can_readback(self) -> bool:
        if isinstance(self.target, NewClient) and self.conversion is None:
            # A private random name can recover an interrupted creation.
            return self.edit_outcome != Outcome.REJECTED
        return self.edit_outcome in {Outcome.ACKNOWLEDGED, Outcome.UNKNOWN}
