"""Older evidence contributes only known dates and amounts to the live report."""

from collections import Counter
from datetime import datetime

import aiosqlite

from sui_bot.monitoring.models import Executions, Money, Window
from sui_bot.orders.models import OrderKind
from sui_bot.payments.reading.archive import historical
from sui_bot.storage.timestamps import to_timestamp


def within(moment: datetime | None, window: Window) -> bool:
    return (
        moment is not None
        and moment <= window.until
        and (window.since is None or window.since <= moment)
    )


async def include_archive(
    conn: aiosqlite.Connection,
    selection: Window,
    admins: str,
    money: Money,
    live: Executions,
) -> tuple[Money, Executions]:
    counts: Counter[str] = Counter()
    until = selection.until
    async for order in historical(conn, until=to_timestamp(until), admins=admins):
        paid = order.verified_at
        applied = order.applied_at
        refund = order.refunded_at
        if within(paid, selection) and order.verified_minor:
            counts["payments"] += 1
            counts["order_minor"] += order.verified_minor
            counts["received_minor"] += order.received_minor or 0
            counts["unknown_received"] += int(order.received_minor is None)
        if within(applied, selection):
            counts[order.kind] += 1
            counts["manual"] += int(order.manual_at is not None)
            counts["free"] += int(order.charge is not None and order.charge.amount_minor == 0)
        if within(refund, selection):
            counts["refunds"] += 1
            counts["returned"] += order.refunded_minor or 0
    return (
        Money(
            money.payments + counts["payments"],
            money.order_minor + counts["order_minor"],
            money.received_minor + counts["received_minor"],
            counts["unknown_received"],
        ),
        Executions(
            live.purchase + counts[OrderKind.PURCHASE],
            live.renew + counts[OrderKind.RENEW],
            live.change + counts[OrderKind.CHANGE],
            live.manual + counts["manual"],
            live.free + counts["free"],
            live.refunds + counts["refunds"],
            live.amount + counts["returned"],
            live.unknown,
        ),
    )
