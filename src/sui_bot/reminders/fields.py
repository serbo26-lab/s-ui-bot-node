"""One typed policy target preserves the identity and order of all four stages."""

import json
import re
from dataclasses import asdict, dataclass
from enum import StrEnum

from sui_bot.identifiers import SQLITE_INTEGER_MAX
from sui_bot.reminders.models import PRE_EXPIRY, Policy, Stage


class Field(StrEnum):
    PAID = "paid"
    TRIAL = "trial"
    ENABLED = "enabled"
    INTERVAL = "interval"


class Unit(StrEnum):
    DAYS = "days"
    HOURS = "hours"

    @property
    def seconds(self) -> int:
        return 86400 if self == self.DAYS else 3600


@dataclass(frozen=True)
class Selection:
    field: Field
    stage: Stage | None = None
    unit: Unit | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.field, Field):
            raise ValueError("An explicit reminder field is required")
        staged = self.field in {Field.ENABLED, Field.INTERVAL}
        if (staged and self.stage not in PRE_EXPIRY) or (not staged and self.stage is not None):
            raise ValueError("Only the four pre-expiry stages can be edited")
        if (self.field == Field.INTERVAL and not isinstance(self.unit, Unit)) or (
            self.field != Field.INTERVAL and self.unit is not None
        ):
            raise ValueError("An interval requires an explicit day or hour unit")

    @property
    def toggle(self) -> bool:
        return self.field != Field.INTERVAL

    @property
    def index(self) -> int:
        if self.stage is None:
            raise ValueError("A staged setting requires a pre-expiry stage")
        return PRE_EXPIRY.index(self.stage)

    def value(self, policy: Policy) -> int:
        if self.field in {Field.PAID, Field.TRIAL}:
            return int(getattr(policy, self.field))
        return int(
            (policy.enabled if self.field == Field.ENABLED else policy.intervals)[self.index]
        )

    def apply(self, policy: Policy, value: int) -> Policy:
        if type(value) is not int or (self.toggle and value not in {0, 1}):
            raise ValueError("A validated policy value is required")
        paid = bool(value) if self.field == Field.PAID else policy.paid
        trial = bool(value) if self.field == Field.TRIAL else policy.trial
        flags = list(policy.enabled)
        intervals = list(policy.intervals)
        if self.field == Field.ENABLED:
            flags[self.index] = bool(value)
        elif self.field == Field.INTERVAL:
            intervals[self.index] = value
        return Policy(
            paid,
            trial,
            (intervals[0], intervals[1], intervals[2], intervals[3]),
            (flags[0], flags[1], flags[2], flags[3]),
        )

    def parse(self, text: str | None) -> int:
        value = text.strip() if text is not None else ""
        if self.unit is None or re.fullmatch(r"\d{1,19}", value, re.ASCII) is None:
            raise ValueError("A positive integer in the selected unit is required")
        seconds = int(value) * self.unit.seconds
        if not 0 < seconds <= SQLITE_INTEGER_MAX:
            raise ValueError("The interval exceeds supported bounds")
        return seconds

    def encode(self) -> str:
        return json.dumps(asdict(self), separators=(",", ":"))

    @classmethod
    def decode(cls, value: str) -> Selection:
        raw = json.loads(value)
        return cls(
            Field(raw["field"]),
            Stage(raw["stage"]) if raw["stage"] is not None else None,
            Unit(raw["unit"]) if raw["unit"] is not None else None,
        )


def encode_policy(policy: Policy) -> str:
    return json.dumps(asdict(policy), separators=(",", ":"))


def decode_policy(value: str) -> Policy:
    raw = json.loads(value)
    return Policy(raw["paid"], raw["trial"], tuple(raw["intervals"]), tuple(raw["enabled"]))
