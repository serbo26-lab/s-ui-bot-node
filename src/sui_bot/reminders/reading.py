"""Compute paid and genuine new-trial candidates from one fresh native observation."""

import json
from datetime import datetime

from sui_bot.reminders.models import Kind, Observation, Target
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.subscriptions.catalog import CatalogChanged, PlanReader
from sui_bot.subscriptions.reading import NativeSubscriptions, observe_clients, recognize_paid
from sui_bot.trials.reading import TrialReads, owned


class ReminderSource:
    def __init__(self, panel: NativeSubscriptions, plans: PlanReader, trials: TrialReads) -> None:
        self.panel, self.plans, self.trials = panel, plans, trials

    async def observe(self, *, now: datetime) -> Observation:
        timestamp = to_timestamp(now)
        plans, grants = await self.plans.read(), await self.trials.current_grants()
        clients = await observe_clients(self.panel)
        paid = recognize_paid(clients, {value.marker: value.offer_key for value in plans})
        titles = {value.offer_key: value.title for value in plans}
        targets = [
            Target(
                self.trials.panel_key,
                access.client.id,
                access.markers.telegram_id,
                Kind.PAID,
                access.client.name,
                titles[access.markers.offer_key],
                access.client.expiry,
            )
            for access in paid
        ]
        # Disabled access still suppresses pre-expiry trial sales reminders.
        # Native traffic counters/quota do not change this entitlement rule.
        paid_owners = frozenset(
            access.markers.telegram_id
            for access in paid
            if access.client.expiry <= 0 or access.client.expiry * 1_000_000 > timestamp
        )
        by_id = {client.id: client for client in clients}
        for grant in grants:
            client = by_id.get(grant.client_id or 0)
            if client is None or not owned(client, grant):
                continue
            title = titles.get(json.loads(grant.source)["offer"])
            if title is None or any(target.client_id == client.id for target in targets):
                raise CatalogChanged()
            targets.append(
                Target(
                    self.trials.panel_key,
                    client.id,
                    grant.telegram_id,
                    Kind.TRIAL,
                    client.name,
                    title,
                    client.expiry,
                )
            )
        if await self.plans.read() != plans or await self.trials.current_grants() != grants:
            raise CatalogChanged()
        return Observation(now, tuple(targets), paid_owners)
