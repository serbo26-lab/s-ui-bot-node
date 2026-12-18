"""Reconcile desired external rows via S-UI's conditional link edit."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from sui_bot.catalog.markers.models import Plan
from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.external_sources.impact import Candidate
from sui_bot.external_sources.models import Catalog, LinkKind
from sui_bot.external_sources.projection import assigned_links, merge
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.storage.database import Database
from sui_bot.subscriptions.reading import recognize_paid
from sui_bot.trials.reading import TrialReads, owned

LOGGER = logging.getLogger(__name__)
BATCH_SIZE = 8


def version(client: NativeClientSummary) -> tuple[object, ...]:
    return client.id, client.created_at, client.name, client.desc, client.enable, client.expiry


class ApplySources(PeriodicWorker):
    def __init__(
        self,
        database: Database,
        panel: NativePanelClient,
        catalog: SourceCatalog,
        *,
        trust: SourceTrust | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.panel, self.catalog, self.clock = panel, catalog, clock
        self.trust = trust or SourceTrust()
        self.plans = CatalogMarkers(database)
        self.trials = TrialReads(database, panel, panel.settings.key)
        self.after = 0
        super().__init__(self.scan, name="external-links", interval=30, logger=LOGGER)

    async def scan(self) -> None:
        catalog = await self.catalog.read()
        if not catalog.sources and catalog.revision == 1:
            return
        plans = await self.plans.read()
        grants = {grant.client_id: grant for grant in await self.trials.current_grants()}
        clients = await self.panel.clients()
        paid = {
            entry.client.id: entry.markers.offer_key
            for entry in recognize_paid(clients, {plan.marker: plan.offer_key for plan in plans})
        }
        managed = {
            card.id: Candidate(card.id, paid.get(card.id), trial=card.id not in paid)
            for card in clients
            if card.id in paid
            or ((grant := grants.get(card.id)) is not None and owned(card, grant))
        }
        batch = sorted(
            (card for card in clients if card.id in managed and card.id > self.after),
            key=lambda card: card.id,
        )[:BATCH_SIZE]
        for card in batch:
            self.after = card.id
            selected = managed[card.id]
            try:
                if not await self.apply(card, selected, catalog, plans):
                    return
            except PanelError:
                LOGGER.warning("Conditional link reconciliation will reread native evidence")
        if len(batch) < BATCH_SIZE:
            self.after = 0

    async def apply(
        self,
        card: NativeClientSummary,
        selected: Candidate,
        catalog: Catalog,
        plans: tuple[Plan, ...],
    ) -> bool:
        guarded = await self.panel.client_for_save(card.id)
        fresh = guarded.client
        if version(fresh) != version(card):
            return True
        proposed: tuple[dict[str, str], ...] = ()
        if fresh.enable and (fresh.expiry <= 0 or fresh.expiry > self.clock().timestamp()):
            assigned = assigned_links(catalog, offer_key=selected.offer_key, trial=selected.trial)
            # Stored and imported subscriptions can outlive a deployment's approval.
            proposed = tuple(
                row
                for row in assigned
                if row["type"] != LinkKind.SUB or self.trust.allows_native(row["uri"])
            )
        rows = merge(fresh.links, proposed)
        if tuple(fresh.links) == rows:
            return True
        if await self.catalog.read() != catalog or await self.plans.read() != plans:
            return False
        if selected.trial and not any(
            owned(fresh, grant) for grant in await self.trials.current_grants()
        ):
            return True
        await self.panel.save_current(guarded, "links", rows)
        return True
