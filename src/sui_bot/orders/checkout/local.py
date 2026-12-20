"""Owner, visibility, selected-period and mapping checks share the reservation transaction."""

from datetime import datetime

import aiosqlite

from sui_bot.catalog import draft_store, entries
from sui_bot.catalog.binding import store as bindings
from sui_bot.catalog.models import SaleState
from sui_bot.features import store as policy
from sui_bot.features.models import Feature
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.orders import admission
from sui_bot.orders import store as orders
from sui_bot.orders.checkout.models import PurchaseSelection, PurchaseUnavailable
from sui_bot.orders.models import ActiveOrderConflict, OrderDisabled
from sui_bot.users.store import reference_for_actor


async def customer(connection: aiosqlite.Connection, origin: View) -> str:
    if origin.actor_id != origin.chat_id:
        raise NavigationUnavailable()
    owner = await reference_for_actor(connection, origin.actor_id)
    if owner is None:
        raise PurchaseUnavailable()
    return owner


async def select(
    connection: aiosqlite.Connection,
    origin: View,
    offer_key: str,
    period_key: str,
    now: datetime,
) -> PurchaseSelection:
    await require_current(connection, origin, now=now)
    owner = await customer(connection, origin)
    if not (await policy.snapshot(connection)).enabled(Feature.CATALOG):
        raise OrderDisabled()
    pending = await orders.active(connection, owner)
    if pending is not None:
        raise ActiveOrderConflict(pending.id)
    await admission.require_clear(connection, owner)
    offer = await entries.load(connection, offer_key, state=SaleState.PUBLISHED)
    identifier = draft_store.KEY.validate_python(period_key)
    period = next((p for p in offer.periods if p.key == identifier and p.available), None)
    binding = await bindings.binding(connection, offer.key)
    if period is None or binding is None:
        raise PurchaseUnavailable()
    return PurchaseSelection(customer_ref=owner, offer=offer, period=period, binding=binding)
