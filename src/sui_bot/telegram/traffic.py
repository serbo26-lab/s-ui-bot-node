"""Supply adaptive units only to templates that opt into a complete size label."""

from sui_bot.content.defaults import stock
from sui_bot.content.models import RichText
from sui_bot.content.rendering import render
from sui_bot.quantities import GIB, decimal_ratio, traffic_gib
from sui_bot.telegram.copy import SqlCopy

UNITS = ((GIB, "gib"), (1 << 20, "mib"), (1 << 10, "kib"))


async def size(copy: SqlCopy, amount: int) -> RichText:
    for scale, unit in UNITS:
        if amount >= scale:
            return await copy.fill("traffic.unit." + unit, value=decimal_ratio(amount, scale, 2))
    return await copy.fill("traffic.unit.bytes", value=str(amount))


async def with_sizes(
    copy: SqlCopy, key: str, counters: dict[str, int], **fields: str | RichText
) -> RichText:
    template = await copy.content.get(key)
    # A custom or old template may already contain a unit or expect a number.
    # Inspect and render the very same SQL revision, including its entities.
    adaptive = template.text == stock()[key].text
    for name, amount in counters.items():
        if adaptive:
            fields[name] = await size(copy, amount)
        elif key == "catalog.period.finite":
            fields[name] = decimal_ratio(amount, GIB, 9)
        else:
            fields[name] = traffic_gib(amount)
    return render(template, fields)
