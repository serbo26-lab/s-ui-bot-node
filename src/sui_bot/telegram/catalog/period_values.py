"""SQL-backed period labels use integer display arithmetic and explicit unknown values."""

from sui_bot.catalog.periods.values import GIB, PeriodValues
from sui_bot.telegram.copy import SqlCopy


def decimal_ratio(value: int, divisor: int, places: int) -> str:
    scale: int = 10**places
    rounded = (value * scale + divisor // 2) // divisor
    whole, fraction = divmod(rounded, scale)
    suffix = str(fraction).zfill(places).rstrip("0")
    return str(whole) + ("," + suffix if suffix else "")


async def period_fields(copy: SqlCopy, values: PeriodValues) -> dict[str, str]:
    unset = await copy.text("catalog.period.unset")
    if values.quota_mode == "limited" and values.quota_bytes is not None:
        quota = (
            await copy.fill(
                "catalog.period.finite", value=decimal_ratio(values.quota_bytes, GIB, 9)
            )
        ).text
    else:
        quota = (
            await copy.text("catalog.period.unlimited")
            if values.quota_mode == "unlimited"
            else unset
        )
    reset = await copy.text("catalog.period.reset_off")
    if values.auto_reset:
        reset = (
            await copy.fill(
                "catalog.period.reset_every",
                days=str(values.reset_days) if values.reset_days else unset,
            )
        ).text
    return {
        "days": str(values.days) if values.days else unset,
        "price": decimal_ratio(values.price_minor, 100, 2) if values.price_minor else unset,
        "quota": quota,
        "reset": reset,
        "availability": await copy.text(
            "catalog.period.enabled" if values.enabled else "catalog.period.disabled"
        ),
    }
