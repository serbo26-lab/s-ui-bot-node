"""SQL-backed period labels use integer display arithmetic and explicit unknown values."""

from sui_bot.catalog.periods.values import PeriodValues
from sui_bot.quantities import decimal_ratio as decimal_ratio
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.traffic import with_sizes


async def quota_label(copy: SqlCopy, amount: int | None) -> str:
    if amount is None:
        return await copy.text("catalog.period.unset")
    if amount == 0:
        return await copy.text("catalog.period.unlimited")
    return (await with_sizes(copy, "catalog.period.finite", {"value": amount})).text


async def period_fields(copy: SqlCopy, values: PeriodValues) -> dict[str, str]:
    unset = await copy.text("catalog.period.unset")
    quota = await quota_label(copy, 0 if values.quota_mode == "unlimited" else values.quota_bytes)
    reset = await copy.text("catalog.period.reset_off")
    if values.auto_reset:
        reset = (
            (await copy.fill("catalog.period.reset_every", days=str(values.reset_days))).text
            if values.reset_days
            else unset
        )
    return {
        "days": str(values.days) if values.days else unset,
        "price": decimal_ratio(values.price_minor, 100, 2) if values.price_minor else unset,
        "quota": quota,
        "reset": reset,
        "availability": await copy.text(
            "catalog.period.enabled" if values.enabled else "catalog.period.disabled"
        ),
    }
