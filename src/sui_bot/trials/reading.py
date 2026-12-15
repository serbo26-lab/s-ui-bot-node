"""Read only new issued trials, correlating current native identity on every entry."""

import json
from datetime import datetime

from sui_bot.catalog.entries import CatalogEntries
from sui_bot.identifiers import positive
from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.storage.database import Database
from sui_bot.subscriptions.catalog import TrialDetails
from sui_bot.subscriptions.reading import NativeSubscriptions, SubscriptionUnavailable
from sui_bot.trials import store
from sui_bot.trials.issuance import observation
from sui_bot.trials.models import Grant, Phase


def owned(client: NativeClientSummary, grant: Grant) -> bool:
    return (
        grant.phase == Phase.ISSUED
        and client.id == grant.client_id
        and client.name == grant.target.name
        and client.desc == grant.target.desc
    )


class TrialReads:
    def __init__(self, database: Database, panel: NativeSubscriptions, panel_key: str) -> None:
        self.database, self.panel, self.panel_key = database, panel, panel_key

    async def list(self, telegram_id: int) -> tuple[NativeClientSummary, ...]:
        positive(telegram_id)
        async with self.database.connect() as connection:
            grant = await store.latest(connection, telegram_id, self.panel_key)
        if grant is None or grant.phase != Phase.ISSUED:
            return ()
        return tuple(client for client in await observation(self.panel) if owned(client, grant))

    async def get(self, telegram_id: int, client_id: int) -> TrialDetails:
        positive(telegram_id)
        positive(client_id)
        async with self.database.connect() as connection:
            grant = await store.latest(connection, telegram_id, self.panel_key)
        if grant is None or grant.client_id != client_id:
            raise SubscriptionUnavailable()
        client = await self.panel.client(client_id)
        if not owned(client, grant):
            raise SubscriptionUnavailable()
        offer = await CatalogEntries(self.database).get(json.loads(grant.source)["offer"])
        return TrialDetails(client, offer.metadata.title)

    async def active_ids(self, *, now: datetime) -> tuple[int, ...]:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("An access observation needs an aware timestamp")
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            async with connection.execute(
                "SELECT DISTINCT telegram_id FROM trial_grants "
                "WHERE panel_key=? AND phase='issued'",
                (self.panel_key,),
            ) as cursor:
                identifiers = tuple(row[0] for row in await cursor.fetchall())
            grants = [
                await store.latest(connection, owner, self.panel_key) for owner in identifiers
            ]
        # A real empty grant history is an empty new-trial population. A failed
        # observation for existing grants is an error, never a successful zero.
        if not grants:
            return ()
        clients = {client.id: client for client in await observation(self.panel)}
        return tuple(
            grant.telegram_id
            for grant in grants
            if grant is not None
            and (client := clients.get(grant.client_id or 0)) is not None
            and owned(client, grant)
            and client.enable
            and (client.expiry <= 0 or client.expiry > int(now.timestamp()))
        )
