"""A durable transport claim grants no independent financial or access authority."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Literal

from sui_bot.applications.models import PreparedApplication


class DispatchCode(StrEnum):
    UNKNOWN = "outcome_unknown"
    LOOKUP_FAILED = "lookup_failed"
    NOT_FOUND = "operation_not_found"
    CONTRACT = "panel_contract_review"
    FUNDING = "financial_review"
    REJECTED = "native_rejection"
    COMMITTED = "native_committed"
    AGGREGATE = "unresolved_committed_attempt"


class ApplicationLeaseLost(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Paid application work has another current owner")


@dataclass(frozen=True)
class ApplicationClaim:
    prepared: PreparedApplication = field(repr=False)
    customer_ref: str = field(repr=False)
    token: str = field(repr=False)
    generation: int
    action: Literal["send", "lookup"]
    lease_until: datetime
