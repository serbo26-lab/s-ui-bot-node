"""Independent terms use explicit quota and exact positive monetary input."""

import pytest
from pydantic import ValidationError

from sui_bot.catalog.models import SQLITE_INTEGER_MAX, Period, PeriodTerms
from sui_bot.catalog.periods.values import GIB, PeriodField, PeriodValues


def test_creation_requires_independent_duration_price_and_explicit_quota():
    values = PeriodValues()
    for field, text in [(PeriodField.DAYS, "30"), (PeriodField.PRICE, "101,25")]:
        with pytest.raises(ValueError):
            values.terms()
        values = values.capture(field, text)
    with pytest.raises(ValueError):
        values.terms()
    assert values.unlimited().terms() == PeriodTerms(days=30, price_minor=10125, quota_bytes=None)


@pytest.mark.parametrize(
    "text,minor", [("1.00", 100), ("1,01", 101), (" 125,5 ", 12550), ("100", 10000)]
)
def test_price_is_integer_minor_units(text, minor):
    assert PeriodValues().capture(PeriodField.PRICE, text).price_minor == minor


@pytest.mark.parametrize(
    "field,text",
    [
        (PeriodField.PRICE, "0"),
        (PeriodField.PRICE, "0,01"),
        (PeriodField.PRICE, "0.99"),
        (PeriodField.PRICE, "-1"),
        (PeriodField.PRICE, "1.001"),
        (PeriodField.PRICE, "1e2"),
        (PeriodField.PRICE, "NaN"),
        (PeriodField.PRICE, "١٠"),
        (PeriodField.PRICE, "1 000"),
        (PeriodField.PRICE, str(SQLITE_INTEGER_MAX)),
        (PeriodField.DAYS, "30.0"),
        (PeriodField.DAYS, "0"),
        (PeriodField.QUOTA, "0.000000000"),
        (PeriodField.QUOTA, "1.0000000000"),
        (PeriodField.QUOTA, "9" * 33),
        (PeriodField.RESET_DAYS, "30"),
    ],
)
def test_invalid_input_does_not_guess_or_truncate_values(field, text):
    with pytest.raises(ValueError):
        PeriodValues().capture(field, text)


@pytest.mark.parametrize(
    "text,quota", [("1.5", GIB * 3 // 2), ("0,1", GIB // 10), ("0." + "0" * 8 + "1", 1)]
)
def test_finite_gib_conversion_uses_integer_rounding_to_nearest_byte(text, quota):
    assert PeriodValues().capture(PeriodField.QUOTA, text).quota_bytes == quota


def test_reset_interval_is_explicit_and_unlimited_clears_the_staged_policy():
    values = PeriodValues(days=30, price_minor=10000).capture(PeriodField.QUOTA, "10")
    enabled = values.reset(True)
    with pytest.raises(ValueError):
        enabled.terms()
    configured = enabled.capture(PeriodField.RESET_DAYS, "7")
    assert configured.terms().reset_days == 7
    assert configured.reset(False).terms().reset_days is None
    unlimited = configured.unlimited()
    assert unlimited.terms().quota_bytes is None
    assert not unlimited.auto_reset
    assert unlimited.reset_days is None
    with pytest.raises(ValueError):
        unlimited.reset(True)


def test_existing_period_retains_its_own_terms_and_availability():
    original = Period(
        "example", PeriodTerms(days=45, price_minor=9500, quota_bytes=GIB), False, 2, 3
    )
    values = PeriodValues.from_period(original)
    assert values.terms() == original.terms
    assert not values.enabled
    changed = values.capture(PeriodField.DAYS, "60")
    assert changed.price_minor == original.terms.price_minor
    assert changed.quota_bytes == GIB


def test_maximum_integer_values_are_not_rounded_through_float():
    values = PeriodValues().capture(PeriodField.PRICE, "92233720368547758.07")
    assert values.price_minor == SQLITE_INTEGER_MAX
    assert values.capture(PeriodField.DAYS, str(SQLITE_INTEGER_MAX)).days == SQLITE_INTEGER_MAX


@pytest.mark.parametrize(
    "fields",
    [
        {"quota_mode": "limited"},
        {"quota_bytes": 1},
        {"quota_mode": "unlimited", "auto_reset": True},
        {"reset_days": 7},
        {"enabled": 1},
    ],
)
def test_partial_value_storage_rejects_inconsistent_or_coerced_policy(fields):
    with pytest.raises(ValidationError):
        PeriodValues(**fields)
