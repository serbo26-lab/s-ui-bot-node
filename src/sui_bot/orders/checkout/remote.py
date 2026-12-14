"""Owner-scoped trial discovery fails closed on ambiguous or malformed pagination."""

from collections.abc import Sequence

from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.integrations.panel.models import Capabilities, SubscriptionSummary
from sui_bot.orders.checkout.models import PurchaseReader, PurchaseUnavailable


async def capabilities(reader: PurchaseReader, panel_id: str) -> Capabilities:
    value = await reader.capabilities()
    if value.panel_id != panel_id:
        raise GroupUnavailable()
    value.require_read("subscriptions.list")
    return value


async def retained_trial(
    reader: PurchaseReader, customer_ref: str, panel_id: str
) -> SubscriptionSummary | None:
    limits = await capabilities(reader, panel_id)
    cursor: str | None = None
    cursors: set[str] = set()
    identifiers: set[str] = set()
    trial: SubscriptionSummary | None = None
    for _ in range(100):
        page = await reader.subscriptions(customer_ref, limit=limits.max_page_size, cursor=cursor)
        if len(page.items) > limits.max_page_size:
            raise PurchaseUnavailable()
        trial = page_trial(page.items, customer_ref, identifiers, trial)
        cursor = page.next_cursor
        if cursor is None:
            return trial
        if not cursor or len(cursor.encode()) > 2048 or cursor in cursors:
            raise PurchaseUnavailable()
        cursors.add(cursor)
    raise PurchaseUnavailable()


def page_trial(
    items: Sequence[SubscriptionSummary],
    customer_ref: str,
    identifiers: set[str],
    trial: SubscriptionSummary | None,
) -> SubscriptionSummary | None:
    for item in items:
        if item.customer_ref != customer_ref or item.id in identifiers:
            raise PurchaseUnavailable()
        identifiers.add(item.id)
        if item.kind == "trial":
            if trial is not None:
                raise PurchaseUnavailable()
            trial = item
    return trial


async def require_command(reader: PurchaseReader, panel_id: str, has_trial: bool) -> None:
    current = await capabilities(reader, panel_id)
    command = "convert_trial" if has_trial else "provision"
    if command not in current.commands:
        raise PurchaseUnavailable()
