"""Delivery metadata excludes request bodies and Telegram references from repr."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

Phase = Literal["ready", "inflight", "done", "failed", "ambiguous"]


class DeliveryConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Delivery identity was reused for a different request")


class DeliveryUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Delivery operation or lease is unavailable")


@dataclass(frozen=True)
class Job:
    id: str = field(repr=False)
    scope: str
    reference: str = field(repr=False)
    recipient_id: int = field(repr=False)
    created_at: datetime
    phase: Phase
    total_steps: int
    completed_steps: int
    outcome_code: str | None


@dataclass(frozen=True)
class Claim:
    job_id: str = field(repr=False)
    ordinal: int
    lease: str = field(repr=False)
    request_name: str
    request_json: str = field(repr=False)
    recipient_id: int = field(repr=False)
    attempt: int


@dataclass(frozen=True)
class KnownResult:
    ordinal: int
    method: str
    message_id: int
