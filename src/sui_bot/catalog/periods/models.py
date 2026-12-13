"""A durable staged period and its logical save receipt."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sui_bot.catalog.periods.values import PeriodField, PeriodValues


class PeriodEditUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The period form is unavailable or changed")


@dataclass(frozen=True)
class PeriodForm:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    offer_key: str
    period_key: str
    base_revision: int
    creating: bool
    revision: int
    phase: Literal["editing", "saved", "cancelled"]
    selected: PeriodField | None
    values: PeriodValues
    expires_at: datetime
    saved_from_revision: int | None

    @property
    def result_key(self) -> str | None:
        return self.period_key if self.phase == "saved" else None


@dataclass(frozen=True)
class PeriodCapture:
    form: PeriodForm | None
    invalid: bool = False
