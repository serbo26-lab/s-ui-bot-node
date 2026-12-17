"""Read money, native target and owner facts from the existing bot records."""

from dataclasses import dataclass, field

import aiosqlite

from sui_bot.catalog.binding import store as bindings
from sui_bot.catalog.binding.models import GroupBinding
from sui_bot.orders import store as orders
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.models import NativeOrderSnapshot, Order, OrderKind
from sui_bot.payments import store as payments
from sui_bot.payments.obligations import store as obligations
from sui_bot.trials import store as trials
from sui_bot.trials.models import Grant, TrialUnavailable


@dataclass(frozen=True)
class PurchaseSource:
    order: Order = field(repr=False)
    snapshot: NativeOrderSnapshot = field(repr=False)
    actor_id: int = field(repr=False)
    binding: GroupBinding
    last_trial: Grant | None = field(repr=False)


async def funded_order(connection: aiosqlite.Connection, order_id: str, customer_ref: str) -> Order:
    order = await orders.get(connection, order_id, customer_ref)
    reference = await payments.reference(connection, order.id, order.customer_ref)
    receipt = await payments.receipt(connection, reference) if reference is not None else None
    if await obligations.read(connection, order, receipt) is None:
        async with connection.execute(
            "SELECT 1 FROM manual_fulfillments WHERE order_id=?", (order.id,)
        ) as cursor:
            if await cursor.fetchone() is None:
                raise ApplicationUnavailable()
    async with connection.execute(
        "SELECT 1 FROM refunded_before_service WHERE order_id=?", (order.id,)
    ) as cursor:
        if await cursor.fetchone():
            raise ApplicationUnavailable()
    return order


async def purchase(
    connection: aiosqlite.Connection, order: Order, panel_key: str
) -> PurchaseSource:
    terms = order.snapshot
    if (
        not isinstance(terms, NativeOrderSnapshot)
        or terms.kind != OrderKind.PURCHASE
        or terms.target.panel_key != panel_key
    ):
        raise ApplicationUnavailable()
    binding = await bindings.binding(connection, terms.offer_key)
    if binding is None or binding.panel_key != panel_key:
        raise ApplicationUnavailable()
    async with connection.execute(
        "SELECT telegram_id FROM customers WHERE customer_ref=?", (order.customer_ref,)
    ) as cursor:
        owner = await cursor.fetchone()
    if owner is None:
        raise ApplicationUnavailable()
    actor_id = int(owner[0])
    try:
        last_trial = await trials.latest(connection, actor_id, panel_key)
    except TrialUnavailable:
        raise ApplicationUnavailable() from None
    return PurchaseSource(order, terms, actor_id, binding, last_trial)
