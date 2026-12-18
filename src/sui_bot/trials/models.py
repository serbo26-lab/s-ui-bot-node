"""Issuance facts retain their meaning after a panel client disappears."""

from dataclasses import dataclass, field
from enum import StrEnum

from pydantic import Field

from sui_bot.catalog.models import Value
from sui_bot.identifiers import SQLITE_INTEGER_MAX, Positive
from sui_bot.integrations.panel.native.creation import NewClient


class TrialUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Trial eligibility or its native basis is unavailable")


class TrialSettings(Value):
    revision: int = Field(strict=True, gt=0, default=1)
    duration_days: Positive = 10
    retention_days: int = Field(strict=True, ge=0, le=SQLITE_INTEGER_MAX, default=10)
    repeat_enabled: bool = Field(strict=True, default=False)
    cooldown_days: int = Field(strict=True, ge=0, le=SQLITE_INTEGER_MAX, default=30)


class Phase(StrEnum):
    RESERVED = "reserved"
    STARTED = "started"
    ISSUED = "issued"
    RECOVERY = "recovery"


@dataclass(frozen=True)
class Grant:
    id: str = field(repr=False)
    telegram_id: int = field(repr=False)
    phase: Phase
    target: NewClient = field(repr=False)
    source: str = field(repr=False)
    client_id: int | None
    created_at: int
    sequence: int
    # Positive createdAt of the issued native card, independent of local reservation time.
    native_created_at: int | None = field(default=None, repr=False)


def has_owner(desc: str, telegram_id: int) -> bool:
    # Any TGID blocks issuance, including old TEST and unmatched PLAN. Do not
    # reuse paid membership, which deliberately excludes such records.
    for token in desc.split():
        key, separator, value = token.partition("=")
        if (
            separator
            and key == "TGID"
            and value.isascii()
            and value.isdecimal()
            and len(value) <= 19
            and int(value) == telegram_id
        ):
            return True
    return False
