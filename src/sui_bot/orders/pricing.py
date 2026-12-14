"""Pure tariff-change pricing preserves exact remaining time and RUB rounding semantics."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from enum import StrEnum

from sui_bot.catalog.models import Period, PeriodTerms
from sui_bot.identifiers import positive
from sui_bot.orders.models import Charge

DAY_MICROSECONDS = 86_400_000_000


class PricingUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("No valid enabled pricing period is available")


class ChangeDirection(StrEnum):
    UPGRADE = "upgrade"
    SAME = "same"
    DOWNGRADE = "downgrade"


@dataclass(frozen=True)
class ChangePrice:
    direction: ChangeDirection
    remaining_microseconds: int
    source_period: Period
    target_period: Period
    raw_minor: Decimal
    charge: Charge | None


def remaining_microseconds(remaining: timedelta) -> int:
    value = (remaining.days * 86_400 + remaining.seconds) * 1_000_000 + remaining.microseconds
    positive(value)
    return value


def nearest_period(periods: Sequence[Period], remaining: timedelta) -> Period:
    duration = remaining_microseconds(remaining)
    available = [period for period in periods if period.enabled]
    if not available:
        raise PricingUnavailable()
    for period in available:
        PeriodTerms.model_validate_json(period.terms.model_dump_json())
    return min(
        available,
        key=lambda period: (
            abs(period.terms.days * DAY_MICROSECONDS - duration),
            -period.terms.days,
            period.key,
        ),
    )


def prorated_change(
    source: Sequence[Period], target: Sequence[Period], remaining: timedelta
) -> ChangePrice:
    duration = remaining_microseconds(remaining)
    original, selected = nearest_period(source, remaining), nearest_period(target, remaining)
    # Compare exact rational daily rates before Decimal conversion or RUB rounding.
    difference = (
        selected.terms.price_minor * original.terms.days
        - original.terms.price_minor * selected.terms.days
    )
    direction = (
        ChangeDirection.UPGRADE
        if difference > 0
        else ChangeDirection.DOWNGRADE
        if difference < 0
        else ChangeDirection.SAME
    )
    with localcontext() as context:
        context.prec = 96
        raw_minor = (
            Decimal(difference)
            * Decimal(duration)
            / Decimal(original.terms.days * selected.terms.days * DAY_MICROSECONDS)
        )
        if direction == ChangeDirection.DOWNGRADE:
            charge = None
        else:
            rubles = int((raw_minor / Decimal(100)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
            if direction == ChangeDirection.UPGRADE:
                rubles = max(1, rubles)
            charge = Charge(base_minor=rubles * 100)
    return ChangePrice(direction, duration, original, selected, raw_minor, charge)
