"""Partial period input stays explicit; integer arithmetic converts display units."""

import re
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from sui_bot.catalog.models import (
    SQLITE_INTEGER_MAX,
    Period,
    PeriodTerms,
    Positive,
    Value,
    require_price,
)
from sui_bot.quantities import GIB as GIB


class PeriodField(StrEnum):
    DAYS = "days"
    PRICE = "price"
    QUOTA = "quota"
    RESET_DAYS = "reset_days"


def _scaled(text: str, scale: int, precision: int) -> int:
    normalized = text.strip().replace(",", ".")
    if len(normalized) > 32 or re.fullmatch(r"\d+(?:\.\d+)?", normalized, re.ASCII) is None:
        raise ValueError("A positive decimal number is required")
    whole, _, fraction = normalized.partition(".")
    if len(fraction) > precision:
        raise ValueError("The value has too many fractional digits")
    denominator: int = 10 ** len(fraction)
    result = (int(whole + fraction) * scale + denominator // 2) // denominator
    if not 0 < result <= SQLITE_INTEGER_MAX:
        raise ValueError("The value exceeds integer storage bounds")
    return result


class PeriodValues(Value):
    days: Positive | None = None
    price_minor: Positive | None = None
    quota_mode: Literal["unset", "limited", "unlimited"] = "unset"
    quota_bytes: Positive | None = None
    auto_reset: bool = Field(default=False, strict=True)
    reset_days: Positive | None = None
    enabled: bool = Field(default=True, strict=True)

    @model_validator(mode="after")
    def consistent_policy(self) -> PeriodValues:
        if (self.quota_mode == "limited") != (self.quota_bytes is not None):
            raise ValueError("Finite quota requires an explicit byte count")
        if self.quota_mode != "limited" and self.auto_reset:
            raise ValueError("Only finite quota supports automatic reset")
        if not self.auto_reset and self.reset_days is not None:
            raise ValueError("Disabled reset cannot have an interval")
        return self

    def terms(self) -> PeriodTerms:
        if self.days is None or self.price_minor is None or self.quota_mode == "unset":
            raise ValueError("Duration, price and quota must be explicitly configured")
        require_price(self.price_minor)
        return PeriodTerms(
            days=self.days,
            price_minor=self.price_minor,
            quota_bytes=self.quota_bytes,
            auto_reset=self.auto_reset,
            reset_days=self.reset_days,
        )

    @classmethod
    def from_period(cls, period: Period) -> PeriodValues:
        return cls(
            days=period.terms.days,
            price_minor=period.terms.price_minor,
            quota_mode="unlimited" if period.terms.quota_bytes is None else "limited",
            quota_bytes=period.terms.quota_bytes,
            auto_reset=period.terms.auto_reset,
            reset_days=period.terms.reset_days,
            enabled=period.enabled,
        )

    def changed(self, **fields: object) -> PeriodValues:
        result = self.model_validate(self.model_dump() | fields)
        if result.price_minor is not None and (
            "price_minor" in fields or fields.get("enabled") is True
        ):
            require_price(result.price_minor)
        return result

    def capture(self, selected: PeriodField, text: str) -> PeriodValues:
        if selected == PeriodField.PRICE:
            return self.changed(price_minor=_scaled(text, 100, 2))
        if selected == PeriodField.QUOTA:
            return self.changed(quota_mode="limited", quota_bytes=_scaled(text, GIB, 9))
        if selected == PeriodField.RESET_DAYS and not self.auto_reset:
            raise ValueError("Enable automatic reset before entering its interval")
        if selected not in {PeriodField.DAYS, PeriodField.RESET_DAYS}:
            raise ValueError("Unknown period field")
        return self.changed(**{selected: _scaled(text, 1, 0)})

    def unlimited(self) -> PeriodValues:
        return self.changed(
            quota_mode="unlimited", quota_bytes=None, auto_reset=False, reset_days=None
        )

    def reset(self, enabled: bool) -> PeriodValues:
        if self.quota_mode != "limited":
            raise ValueError("Only finite quota supports automatic reset")
        return self.changed(auto_reset=enabled, reset_days=self.reset_days if enabled else None)
