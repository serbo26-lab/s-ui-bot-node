"""Nearest independent periods and exact prorating match the agreed commercial price rule."""

from datetime import timedelta
from decimal import Decimal, localcontext

import pytest
from pydantic import ValidationError

from sui_bot.catalog.models import Period, PeriodTerms
from sui_bot.orders.pricing import (
    ChangeDirection,
    PricingUnavailable,
    nearest_period,
    prorated_change,
)


def period(key, days, price, *, enabled=True):
    return Period(key, PeriodTerms(days=days, price_minor=price, quota_bytes=None), enabled, 0, 1)


def test_source_and_target_choose_their_nearest_period_independently():
    source = (period("short", 30, 10000), period("long", 90, 27000))
    target = (period("short", 15, 10000), period("long", 45, 27000))
    quote = prorated_change(source, target, timedelta(days=44))
    assert quote.source_period.key == "short"
    assert quote.target_period.key == "long"
    assert quote.direction == ChangeDirection.UPGRADE
    assert quote.charge.base_minor == 11700


def test_equal_distance_prefers_the_longer_period_and_then_a_stable_key():
    choices = (period("short", 30, 10000), period("z_long", 90, 30000), period("a_long", 90, 30000))
    assert nearest_period(choices, timedelta(days=60)).key == "a_long"
    assert nearest_period(tuple(reversed(choices)), timedelta(days=60)).key == "a_long"


def test_disabled_nearest_period_does_not_participate():
    choices = (period("near", 30, 10000, enabled=False), period("far", 90, 20000))
    assert nearest_period(choices, timedelta(days=30)).key == "far"


@pytest.mark.parametrize("choices", [(), (period("disabled", 30, 10000, enabled=False),)])
def test_empty_enabled_prices_are_unavailable(choices):
    with pytest.raises(PricingUnavailable):
        nearest_period(choices, timedelta(days=1))


def test_remaining_time_is_exact_not_rounded_to_whole_days_or_seconds():
    source = (period("month", 30, 30000),)
    target = (period("month", 30, 60000),)
    quote = prorated_change(source, target, timedelta(hours=12, microseconds=1))
    assert quote.remaining_microseconds == 43_200_000_001
    assert quote.raw_minor > Decimal(500)
    assert quote.charge.base_minor == 500


@pytest.mark.parametrize(
    "difference,expected", [(49, 100), (50, 100), (149, 100), (150, 200), (250, 300)]
)
def test_rub_rounding_is_half_up_with_one_rub_minimum_for_positive_difference(difference, expected):
    quote = prorated_change(
        (period("day", 1, 10000),), (period("day", 1, 10000 + difference),), timedelta(days=1)
    )
    assert quote.charge.base_minor == expected
    assert quote.raw_minor == Decimal(difference)


def test_tiny_positive_delta_never_becomes_a_free_change():
    quote = prorated_change(
        (period("long", 365, 10000),), (period("long", 365, 10001),), timedelta(microseconds=1)
    )
    assert quote.direction == ChangeDirection.UPGRADE
    assert quote.raw_minor > 0
    assert quote.charge.base_minor == 100


def test_equal_rational_daily_price_is_free_even_for_different_period_lengths():
    quote = prorated_change(
        (period("month", 30, 10000),), (period("quarter", 90, 30000),), timedelta(days=17)
    )
    assert quote.direction == ChangeDirection.SAME
    assert quote.raw_minor == 0
    assert quote.charge.base_minor == 0


def test_lower_daily_price_is_a_prohibited_downgrade_not_a_free_charge():
    quote = prorated_change(
        (period("month", 30, 30000),), (period("quarter", 90, 30000),), timedelta(days=17)
    )
    assert quote.direction == ChangeDirection.DOWNGRADE
    assert quote.raw_minor < 0
    assert quote.charge is None


def test_global_decimal_precision_does_not_change_direction_or_charge():
    source = (period("source", 31, 10**14 + 1),)
    target = (period("target", 31, 10**14 + 2),)
    with localcontext() as context:
        context.prec = 3
        low = prorated_change(source, target, timedelta(days=1))
    with localcontext() as context:
        context.prec = 80
        high = prorated_change(source, target, timedelta(days=1))
    assert low == high
    assert low.direction == ChangeDirection.UPGRADE
    assert low.charge.base_minor == 100


@pytest.mark.parametrize("remaining", [timedelta(0), timedelta(seconds=-1)])
def test_expired_or_perpetual_repurchase_does_not_use_active_prorating(remaining):
    source, target = (period("one", 30, 10000),), (period("two", 30, 20000),)
    with pytest.raises(ValueError):
        prorated_change(source, target, remaining)


def test_period_terms_are_revalidated_before_arithmetic():
    invalid = period("one", 30, 10000)
    invalid = Period(invalid.key, invalid.terms.model_copy(update={"days": 0}), True, 0, 1)
    with pytest.raises(ValidationError):
        nearest_period((invalid,), timedelta(days=1))


def test_output_charge_still_enforces_sqlite_money_range():
    from sui_bot.identifiers import SQLITE_INTEGER_MAX

    source, target = (period("old", 1, 100),), (period("new", 1, SQLITE_INTEGER_MAX),)
    remaining = timedelta(days=2)
    with pytest.raises(ValidationError):
        prorated_change(source, target, remaining)
