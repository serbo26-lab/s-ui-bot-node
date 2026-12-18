"""Observe completion of new grants; never mutate clients or import old TEST records."""

from collections.abc import Mapping
from datetime import datetime

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import from_timestamp, to_timestamp
from sui_bot.subscriptions.catalog import CatalogChanged
from sui_bot.subscriptions.markers import paid_markers
from sui_bot.subscriptions.reading import NativeSubscriptions, observe_clients
from sui_bot.trials import store
from sui_bot.trials.history_store import Ending, EndReason, record
from sui_bot.trials.models import Grant
from sui_bot.trials.reading import owned, same_identity


def completion(
    grant: Grant,
    client: NativeClientSummary | None,
    aliases: Mapping[str, str],
    now: datetime,
) -> Ending | None:
    if grant.native_created_at is None:
        return None
    if client is None:
        # External deletion has no native timestamp. Do not guess its date from
        # a frozen expiry that an administrator may have changed in the panel.
        return Ending(now, now, EndReason.ABSENCE)
    if owned(client, grant):
        if 0 < client.expiry <= int(now.timestamp()):
            finished = from_timestamp(client.expiry * 1_000_000)
            if to_timestamp(finished) >= grant.created_at:
                return Ending(finished, now, EndReason.EXPIRY)
        return None
    if same_identity(client, grant):
        markers = paid_markers(client.desc, aliases)
        if markers is not None and markers.telegram_id == grant.telegram_id:
            return Ending(now, now, EndReason.PAID)
    return None


class TrialHistory:
    def __init__(self, database: Database, panel: NativeSubscriptions, panel_key: str) -> None:
        self.database, self.panel, self.panel_key = database, panel, panel_key

    async def observe(self, *, now: datetime, after: int = 0) -> int:
        to_timestamp(now)
        if type(after) is not int or after < 0:
            raise ValueError("Invalid trial observation position")
        async with self.database.connect() as connection:
            grants = await store.awaiting_endings(connection, self.panel_key, after)
        if not grants:
            return 0
        plans = await CatalogMarkers(self.database).read()
        aliases = {plan.marker: plan.offer_key for plan in plans}
        clients = {client.id: client for client in await observe_clients(self.panel)}
        endings = []
        for grant in grants:
            value = completion(grant, clients.get(grant.client_id or 0), aliases, now)
            if value is not None:
                endings.append((grant, value))
        if await CatalogMarkers(self.database).read() != plans:
            raise CatalogChanged()
        if endings:
            await self.persist(endings)
        return grants[-1].sequence if len(grants) == 32 else 0

    async def persist(self, endings: list[tuple[Grant, Ending]]) -> None:
        async with self.database.transaction() as connection:
            for grant, value in endings:
                await record(connection, grant, value)
