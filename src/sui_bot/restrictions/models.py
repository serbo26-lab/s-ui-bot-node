"""Immutable administrative facts for the existing customer identity."""

from dataclasses import dataclass, field
from datetime import datetime


class RestrictionUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The restriction command or its subject is unavailable")


class RestrictionConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Customer restrictions changed; refresh the profile")


@dataclass(frozen=True)
class Event:
    revision: int
    telegram_id: int = field(repr=False)
    actor_id: int = field(repr=False)
    blocked: bool
    reason: str = field(repr=False)
    created_at: datetime


@dataclass(frozen=True)
class State:
    blocked: bool
    protected: bool
    last: Event | None

    @property
    def revision(self) -> int:
        return self.last.revision if self.last is not None else 0
