"""Immutable administrative facts for the existing customer identity."""

from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from sui_bot.content.models import utf16_length
from sui_bot.identifiers import Positive


class RestrictionUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The restriction command or its subject is unavailable")


class RestrictionConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Customer restrictions changed; refresh the profile")


def normalized_reason(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("A restriction reason must be text")
    normalized = value.strip()
    if utf16_length(normalized) > 2048:
        raise ValueError("The restriction reason exceeds its display limit")
    return normalized


class Command(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, hide_input_in_errors=True)

    actor_id: Positive = Field(repr=False)
    telegram_id: Positive = Field(repr=False)
    blocked: bool
    reason: str = Field(max_length=2048, repr=False)
    expected_revision: int = Field(ge=0)
    command_id: str = Field(pattern=r"^[0-9a-f]{32}$", repr=False)
    now: datetime

    @field_validator("reason", mode="before")
    @classmethod
    def normalized(cls, value: object) -> str:
        return normalized_reason(value)

    @model_validator(mode="after")
    def required_reason(self) -> Command:
        if self.blocked and not self.reason:
            raise ValueError("Blocking requires a reason")
        return self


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
