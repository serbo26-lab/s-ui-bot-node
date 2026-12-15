"""Application preconditions retain paid obligations when automatic work is unsafe."""

from enum import StrEnum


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
