"""Validated immutable draft values; amounts are integer RUB minor units."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from sui_bot.content.models import RichText
from sui_bot.identifiers import SQLITE_INTEGER_MAX as SQLITE_INTEGER_MAX
from sui_bot.identifiers import Positive as Positive

MIN_PRICE_MINOR = 100


class PriceBelowMinimum(ValueError):
    def __init__(self) -> None:
        super().__init__("A paid period must cost at least one ruble")


def require_price(price: int) -> None:
    if price < MIN_PRICE_MINOR:
        raise PriceBelowMinimum()


CatalogKey = Annotated[str, StringConstraints(strict=True, pattern=r"^[a-z][a-z0-9_]{0,47}$")]


class CatalogConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Catalog revision or stable key conflicts")


class CatalogUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Catalog offer is unavailable")


class LastAvailablePeriod(RuntimeError):
    def __init__(self) -> None:
        super().__init__("A published or hidden offer needs an available renewal period")


class Value(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class OfferMetadata(Value):
    title: str = Field(strict=True, min_length=1, max_length=256)
    description: RichText = Field(default_factory=lambda: RichText(""))

    @field_validator("title")
    @classmethod
    def single_line(cls, value: str) -> str:
        if not value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("An offer title must be a nonempty single line")
        return value


class PeriodTerms(Value):
    days: Positive
    price_minor: Positive
    currency: Literal["RUB"] = "RUB"
    scale: Literal[2] = 2
    quota_bytes: Positive | None
    auto_reset: bool = Field(default=False, strict=True)
    reset_days: Positive | None = None

    @model_validator(mode="after")
    def reset_policy(self) -> PeriodTerms:
        if self.quota_bytes is None and (self.auto_reset or self.reset_days is not None):
            raise ValueError("Unlimited quota cannot have a traffic reset policy")
        if self.auto_reset != (self.reset_days is not None):
            raise ValueError("Automatic reset requires an explicit positive reset interval")
        return self


@dataclass(frozen=True)
class Period:
    key: str
    terms: PeriodTerms
    enabled: bool
    position: int
    revision: int

    @property
    def available(self) -> bool:
        return self.enabled and self.terms.price_minor >= MIN_PRICE_MINOR


class SaleState(StrEnum):
    DRAFT = "draft"
    HIDDEN = "hidden"
    PUBLISHED = "published"


@dataclass(frozen=True)
class Offer:
    key: str
    metadata: OfferMetadata
    revision: int
    position: int
    periods: tuple[Period, ...]
    created_at: datetime
    updated_at: datetime
    state: SaleState
