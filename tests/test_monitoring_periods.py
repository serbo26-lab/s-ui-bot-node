"""Monitoring uses calendar dates in its timezone instead of rolling seconds."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from sui_bot.monitoring.models import Period
from sui_bot.monitoring.periods import window


@pytest.mark.parametrize(
    "period,since",
    [
        (Period.TODAY, datetime(2026, 12, 16, 21, tzinfo=UTC)),
        (Period.WEEK, datetime(2026, 12, 10, 21, tzinfo=UTC)),
        (Period.MONTH, datetime(2026, 11, 17, 21, tzinfo=UTC)),
        (Period.ALL, None),
    ],
)
def test_current_calendar_day_is_included_and_all_has_no_invented_start(period, since):
    now = datetime(2026, 12, 17, 10, 30, tzinfo=UTC)
    result = window(period, now, ZoneInfo("Europe/Moscow"))
    assert result.since == since
    assert result.until == now
    assert result.timezone == "Europe/Moscow"


@pytest.mark.parametrize(
    "now,since",
    [
        (datetime(2026, 3, 8, 18, tzinfo=UTC), datetime(2026, 3, 8, 5, tzinfo=UTC)),
        (datetime(2026, 11, 1, 20, tzinfo=UTC), datetime(2026, 11, 1, 4, tzinfo=UTC)),
    ],
)
def test_day_start_uses_midnight_offset_across_both_dst_transitions(now, since):
    assert window(Period.TODAY, now, ZoneInfo("America/New_York")).since == since


def test_naive_clock_and_unknown_period_are_not_silently_normalized():
    with pytest.raises(ValueError):
        window(Period.TODAY, datetime(2026, 12, 17), ZoneInfo("UTC"))
    with pytest.raises(ValueError):
        window("rolling", datetime(2026, 12, 17, tzinfo=UTC), ZoneInfo("UTC"))
