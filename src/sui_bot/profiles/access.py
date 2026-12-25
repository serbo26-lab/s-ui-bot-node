"""Re-use native customer ownership and genuine grants for staff observations."""

from dataclasses import dataclass
from datetime import datetime

from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.subscriptions.catalog import CatalogChanged, CustomerSubscriptions
from sui_bot.subscriptions.reading import PaidSubscriptions
from sui_bot.users.access import enabled_access


@dataclass(frozen=True)
class Card:
    client: NativeClientSummary
    plan: str
    trial: bool = False


@dataclass(frozen=True)
class Observation:
    cards: tuple[Card, ...]
    active: tuple[Card, ...]
    plans: tuple[str, ...]


async def observe(source: CustomerSubscriptions, actor: int, now: datetime) -> Observation:
    plans = await source.plans.read()
    titles = {p.offer_key: p.title for p in plans}
    reader = PaidSubscriptions(source.panel, {p.marker: p.offer_key for p in plans})
    owned = await reader.list(actor)
    cards = [Card(p.client, titles[p.markers.offer_key]) for p in owned]
    if source.trials is None:
        raise CatalogChanged()
    for trial in await source.trials.list(actor):
        proof = await source.trials.get(actor, trial.id)
        cards.append(Card(proof.client, proof.offer_title, True))
    if len({c.client.id for c in cards}) != len(cards) or await source.plans.read() != plans:
        raise CatalogChanged()
    cards.sort(key=lambda c: (c.client.created_at, c.client.id), reverse=True)
    return Observation(
        tuple(cards),
        tuple(c for c in cards if enabled_access(c.client, now)),
        tuple(dict.fromkeys(c.plan for c in cards))[:5],
    )
