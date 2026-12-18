"""Today and seven/thirty calendar days follow the display timezone, including DST."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sui_bot.monitoring.models import Period, Window
from sui_bot.storage.timestamps import to_timestamp


def window(period: Period, now: datetime, timezone: ZoneInfo) -> Window:
    if not isinstance(period, Period):
        raise ValueError("An agreed monitoring period is required")
    to_timestamp(now)
    if period == Period.ALL:
        since = None
    else:
        days = {Period.TODAY: 1, Period.WEEK: 7, Period.MONTH: 30}[period]
        first_date = now.astimezone(timezone).date() - timedelta(days=days - 1)
        since = datetime.combine(first_date, time.min, timezone).astimezone(UTC)
    return Window(period, since, now.astimezone(UTC), timezone.key)
