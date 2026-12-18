"""Older evidence contributes only known dates and amounts to the live report."""

from collections import Counter

import aiosqlite

from sui_bot.monitoring.models import Executions, Money, Window
from sui_bot.orders.models import OrderKind
from sui_bot.payments.reading.archive import historical
from sui_bot.storage.timestamps import to_timestamp


async def include_archive(
    conn: aiosqlite.Connection,
    selection: Window,
    admins: str,
    money: Money,
    live: Executions,
) -> tuple[Money, Executions]:
    counts: Counter[str] = Counter()
    since, until = selection.since, selection.until
    async for order in historical(conn, until=to_timestamp(until), admins=admins):
        paid = order.verified_at
        applied = order.applied_at
        refund = order.refunded_at
        if paid and paid <= until and (since is None or since <= paid) and order.verified_minor:
            counts["payments"] += 1
            counts["order_minor"] += order.verified_minor
            counts["received_minor"] += order.received_minor or 0
            counts["unknown_received"] += int(order.received_minor is None)
        if applied and applied <= until and (since is None or since <= applied):
            counts[order.kind] += 1
            counts["manual"] += int(order.manual_at is not None)
            counts["free"] += int(order.charge is not None and order.charge.amount_minor == 0)
        if refund and refund <= until and (since is None or since <= refund):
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
