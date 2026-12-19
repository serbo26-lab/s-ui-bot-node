"""Read current eligible access for an estimate; create no panel-side membership registry."""

from dataclasses import dataclass
from datetime import datetime

from sui_bot.external_sources.models import Definition, SourceUnavailable
from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.subscriptions.catalog import CatalogChanged, PlanReader
from sui_bot.subscriptions.reading import NativeSubscriptions, observe_clients, recognize_paid
from sui_bot.trials.reading import TrialReads, owned


@dataclass(frozen=True)
class Candidate:
    client_id: int
    offer_key: str | None = None
    trial: bool = False


def version(client: NativeClientSummary) -> tuple[object, ...]:
    return client.id, client.created_at, client.name, client.desc, client.enable, client.expiry


class InspectionInventory:
    """Compare every observed list and card in one read-only inspection."""

    def __init__(self) -> None:
        self._rows: dict[int, tuple[object, ...]] | None = None

    @staticmethod
    def _identity(card: NativeClientSummary) -> tuple[object, ...]:
        return (*version(card), card.group, card.volume)

    def check_list(self, clients: tuple[NativeClientSummary, ...]) -> None:
        rows = {card.id: self._identity(card) for card in clients}
        if self._rows is None:
            self._rows = rows
        elif rows != self._rows:
            raise SourceUnavailable()

    def check_card(self, client_id: int, card: NativeClientSummary) -> None:
        if self._rows is None or self._rows.get(client_id) != self._identity(card):
            raise SourceUnavailable()


def selected(value: Definition | None, candidate: Candidate) -> bool:
    return (
        value is not None
        and value.enabled
        and (
            value.assignment.trial
            if candidate.trial
            else candidate.offer_key in value.assignment.offer_keys
        )
    )


def estimate(
    candidates: tuple[Candidate, ...], before: Definition | None, after: Definition | None
) -> int:
    return sum(
        selected(before, candidate) or selected(after, candidate) for candidate in candidates
    )


class AudienceReads:
    def __init__(
        self, panel: NativeSubscriptions | None, plans: PlanReader, trials: TrialReads | None
    ) -> None:
        self.panel, self.plans, self.trials = panel, plans, trials

    async def read(
        self,
        *,
        now: datetime,
        include_inactive: bool = False,
        inventory: InspectionInventory | None = None,
    ) -> tuple[Candidate, ...]:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("An access observation needs an aware timestamp")
        if self.panel is None or self.trials is None:
            raise SourceUnavailable()
        plans, grants = await self.plans.read(), await self.trials.current_grants()
        clients = await observe_clients(self.panel)
        if inventory is not None:
            inventory.check_list(clients)
        active = {
            client.id: client
            for client in clients
            if include_inactive
            or (client.enable and (client.expiry <= 0 or client.expiry > int(now.timestamp())))
        }
        paid = recognize_paid(
            tuple(active.values()), {plan.marker: plan.offer_key for plan in plans}
        )
        result = {
            access.client.id: Candidate(access.client.id, access.markers.offer_key)
            for access in paid
        }
        for grant in grants:
            client = active.get(grant.client_id or 0)
            if client is not None and client.id not in result and owned(client, grant):
                result[client.id] = Candidate(client.id, trial=True)
        if await self.plans.read() != plans or await self.trials.current_grants() != grants:
            raise CatalogChanged()
        return tuple(result.values())
