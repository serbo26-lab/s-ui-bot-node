"""Stable stages and one validated schedule shared by paid and new-trial access."""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sui_bot.identifiers import SQLITE_INTEGER_MAX
from sui_bot.storage.timestamps import to_timestamp

SCOPE = "expiry_reminder"


class Kind(StrEnum):
    PAID = "paid"
    TRIAL = "trial"


class Stage(StrEnum):
    FIRST = "before_1"
    SECOND = "before_2"
    THIRD = "before_3"
    FOURTH = "before_4"
    EXPIRED = "expired"


PRE_EXPIRY = (Stage.FIRST, Stage.SECOND, Stage.THIRD, Stage.FOURTH)


@dataclass(frozen=True)
class Policy:
    paid: bool = True
    trial: bool = True
    intervals: tuple[int, int, int, int] = (259200, 172800, 86400, 43200)
    enabled: tuple[bool, bool, bool, bool] = (True, True, True, True)

    def __post_init__(self) -> None:
        if (
            type(self.paid) is not bool
            or type(self.trial) is not bool
            or type(self.intervals) is not tuple
            or len(self.intervals) != 4
            or any(
                type(value) is not int or not 0 < value <= SQLITE_INTEGER_MAX
                for value in self.intervals
            )
            or type(self.enabled) is not tuple
            or len(self.enabled) != 4
            or any(type(value) is not bool for value in self.enabled)
        ):
            raise ValueError("Four positive reminder intervals and explicit switches are required")
        if any(
            left <= right
            for left, right in zip(self.intervals[:-1], self.intervals[1:], strict=True)
        ):
            raise ValueError("Reminder intervals must be unique and strictly descending")

    def stage(self, expiry: int, *, now: datetime) -> Stage | None:
        # Native expiry uses seconds; compare in integer microseconds without
        # rounding away a subsecond boundary or converting Int64 to float.
        remaining = expiry * 1_000_000 - to_timestamp(now)
        if expiry <= 0:
            return None
        if remaining <= 0:
            return Stage.EXPIRED
        applicable = [
            stage
            for stage, seconds, enabled in zip(
                PRE_EXPIRY, self.intervals, self.enabled, strict=True
            )
            if enabled and remaining <= seconds * 1_000_000
        ]
        return applicable[-1] if applicable else None

    def includes(self, kind: Kind) -> bool:
        return self.paid if kind == Kind.PAID else self.trial


@dataclass(frozen=True)
class Target:
    panel_key: str = field(repr=False)
    client_id: int = field(repr=False)
    telegram_id: int = field(repr=False)
    kind: Kind
    name: str = field(repr=False)
    tariff: str = field(repr=False)
    expiry: int


@dataclass(frozen=True)
class QueueItem:
    target: Target = field(repr=False)
    stage: Stage
    informational: bool = False

    @property
    def reference(self) -> str:
        # Type/name/interval edits never open another send for the same owner,
        # client, expiry and stable stage. A renewal changes the expiry cycle.
        identity = [
            self.target.panel_key,
            self.target.client_id,
            self.target.telegram_id,
            self.target.expiry,
            self.stage,
        ]
        return hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Observation:
    observed_at: datetime
    targets: tuple[Target, ...] = field(repr=False)
    paid_owners: frozenset[int] = field(repr=False)

    def candidates(self, policy: Policy) -> tuple[QueueItem, ...]:
        result = []
        for target in self.targets:
            stage = policy.stage(target.expiry, now=self.observed_at)
            if stage is None or not policy.includes(target.kind):
                continue
            has_paid = target.kind == Kind.TRIAL and target.telegram_id in self.paid_owners
            if has_paid and stage != Stage.EXPIRED:
                continue
            result.append(QueueItem(target, stage, informational=has_paid))
        return tuple(
            sorted(
                result,
                key=lambda row: (
                    row.target.expiry,
                    row.target.name,
                    row.target.client_id,
                    row.target.telegram_id,
                ),
            )
        )
