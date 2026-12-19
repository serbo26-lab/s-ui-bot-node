"""Supply adaptive units only to templates that opt into a complete size label."""

from sui_bot.content.defaults import stock
from sui_bot.content.models import RichText
from sui_bot.content.rendering import render
from sui_bot.quantities import GIB, decimal_ratio, quota_ratio, traffic_gib
from sui_bot.telegram.copy import SqlCopy

UNITS = ((GIB, "gib"), (1 << 20, "mib"), (1 << 10, "kib"))

LIMITS = {
    "catalog.period.finite": "value",
    "trial.quota": "value",
    "access.traffic.finite": "limit",
}


async def size(copy: SqlCopy, amount: int, *, quota: bool = False) -> RichText:
    for scale, unit in UNITS:
        if amount >= scale:
            number = quota_ratio(amount, scale) if quota else decimal_ratio(amount, scale, 2)
            return await copy.fill("traffic.unit." + unit, value=number)
    return await copy.fill("traffic.unit.bytes", value=str(amount))


async def with_sizes(
    copy: SqlCopy, key: str, counters: dict[str, int], **fields: str | RichText
) -> RichText:
    template = await copy.content.get(key)
    # A custom or old template may already contain a unit or expect a number.
    # Inspect and render the very same SQL revision, including its entities.
    adaptive = template.text == stock()[key].text
    for name, amount in counters.items():
        quota = LIMITS.get(key) == name
        if adaptive:
            fields[name] = await size(copy, amount, quota=quota)
        else:
            fields[name] = quota_ratio(amount, GIB) if quota else traffic_gib(amount)
    return render(template, fields)
