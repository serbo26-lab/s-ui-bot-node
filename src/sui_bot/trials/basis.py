"""R01 selects the cheapest saleable public period before individual discounts."""

from dataclasses import dataclass

import aiosqlite

from sui_bot.catalog import entries
from sui_bot.catalog.binding import store as bindings
from sui_bot.catalog.binding.models import GroupBinding
from sui_bot.catalog.models import MIN_PRICE_MINOR, Offer, Period, SaleState
from sui_bot.trials.models import TrialUnavailable


@dataclass(frozen=True)
class Basis:
    offer: Offer
    period: Period
    binding: GroupBinding


async def select(
    connection: aiosqlite.Connection, panel_key: str, *, inherited: bool = False
) -> Basis:
    # Do not silently move issued trials to a different group or quota just
    # because the former cheapest public price now requires correction.
    async with connection.execute(
        "SELECT p.offer_key,p.key FROM catalog_periods p "
        "JOIN catalog_offers o ON o.key=p.offer_key "
        "WHERE o.state='published' AND p.enabled=1 AND p.price_minor>=? "
        "AND p.currency='RUB' ORDER BY p.price_minor,o.position,o.key,p.position,p.key LIMIT 1",
        (1 if inherited else MIN_PRICE_MINOR,),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise TrialUnavailable()
    offer = await entries.load(connection, row["offer_key"], state=SaleState.PUBLISHED)
    period = next(value for value in offer.periods if value.key == row["key"])
    binding = await bindings.binding(connection, offer.key)
    if not period.available or binding is None or binding.panel_key != panel_key:
        # Broken settings must not silently substitute a more expensive basis.
        raise TrialUnavailable()
    return Basis(offer, period, binding)
