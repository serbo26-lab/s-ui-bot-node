"""Application preconditions retain paid obligations when automatic work is unsafe."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sui_bot.integrations.panel.command_requests import CommandRequest


class ReviewCode(StrEnum):
    OWNER = "ownership_changed"
    PROFILE = "profile_changed"
    REVISION = "quote_revision_changed"
    KIND = "subscription_kind"


class ApplicationReviewRequired(RuntimeError):
    def __init__(self, code: ReviewCode) -> None:
        super().__init__(code.value)
        self.code = code


class ApplicationUnsupported(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The panel application kind is not implemented")


class ApplicationUnpaid(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Verified money is required before paid application preparation")


@dataclass(frozen=True)
class PreparedApplication:
    order_id: str = field(repr=False)
    snapshot_hash: str = field(repr=False)
    request: CommandRequest = field(repr=False)
    created_at: datetime
