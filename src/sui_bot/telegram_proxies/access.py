"""Current proxy rights use native terms, never enable, traffic or payment provenance."""

from datetime import datetime

from sui_bot.identifiers import positive
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.subscriptions.catalog import CatalogChanged, PlanReader
from sui_bot.subscriptions.reading import NativeSubscriptions, observe_clients, recognize_paid
from sui_bot.telegram_proxies.models import ProxyUnavailable, Rights
from sui_bot.trials.reading import TrialReads, owned


class ProxyRights:
    def __init__(
        self, panel: NativeSubscriptions | None, plans: PlanReader, trials: TrialReads | None
    ) -> None:
        self.panel, self.plans, self.trials = panel, plans, trials

    async def read(self, actor_id: int, *, now: datetime) -> Rights:
        positive(actor_id)
        timestamp = to_timestamp(now)
        if self.panel is None or self.trials is None:
            raise ProxyUnavailable()
        plans, grants = await self.plans.read(), await self.trials.current_grants()
        clients = await observe_clients(self.panel)
        paid = recognize_paid(clients, {value.marker: value.offer_key for value in plans})
        paid_right = any(
            access.markers.telegram_id == actor_id
            and (access.client.expiry <= 0 or access.client.expiry * 1_000_000 > timestamp)
            for access in paid
        )
        by_id = {client.id: client for client in clients}
        trial_right = any(
            grant.telegram_id == actor_id
            and (client := by_id.get(grant.client_id or 0)) is not None
            and owned(client, grant)
            and (client.expiry <= 0 or client.expiry * 1_000_000 > timestamp)
            for grant in grants
        )
        if await self.plans.read() != plans or await self.trials.current_grants() != grants:
            raise CatalogChanged()
        return Rights(paid_right, trial_right)
