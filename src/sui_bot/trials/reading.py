"""Read only new issued trials, correlating current native identity on every entry."""

from datetime import datetime

from sui_bot.identifiers import positive
from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.storage.database import Database
from sui_bot.subscriptions.catalog import TrialDetails
from sui_bot.subscriptions.reading import (
    NativeSubscriptions,
    SubscriptionUnavailable,
    observe_clients,
)
from sui_bot.trials import store
from sui_bot.trials.models import Grant, Phase, TrialUnavailable


def same_identity(client: NativeClientSummary, grant: Grant) -> bool:
    return (
        grant.phase == Phase.ISSUED
        and client.id == grant.client_id
        and client.name == grant.target.name
        and client.created_at > 0
        and client.created_at == grant.native_created_at
    )


def owned(client: NativeClientSummary, grant: Grant) -> bool:
    return same_identity(client, grant) and client.desc == grant.target.desc


class TrialReads:
    def __init__(self, database: Database, panel: NativeSubscriptions, panel_key: str) -> None:
        self.database, self.panel, self.panel_key = database, panel, panel_key

    async def list(self, telegram_id: int) -> tuple[NativeClientSummary, ...]:
        positive(telegram_id)
        async with self.database.connect() as connection:
            grant = await store.latest(connection, telegram_id, self.panel_key)
        if grant is None or grant.phase != Phase.ISSUED:
            return ()
        return tuple(client for client in await observe_clients(self.panel) if owned(client, grant))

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
        return TrialDetails(client, "")

    async def current_grants(self) -> tuple[Grant, ...]:
        """Latest genuinely issued grants; old panel TEST cards grant no membership."""
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            async with connection.execute(
                store.GRANTS + "WHERE g.telegram_id IN ("
                "SELECT telegram_id FROM trial_grants WHERE panel_key=? AND phase='issued') "
                "AND g.sequence=(SELECT MAX(newest.sequence) FROM trial_grants newest "
                "WHERE newest.telegram_id=g.telegram_id) ORDER BY g.telegram_id",
                (self.panel_key,),
            ) as cursor:
                rows = await cursor.fetchall()
        # Match latest() semantics across panels and later unresolved attempts,
        # with one indexed query rather than one query per historic participant.
        if any(row["panel_key"] != self.panel_key for row in rows):
            raise TrialUnavailable()
        grants = tuple(store.decode(row) for row in rows)
        return tuple(grant for grant in grants if grant.phase == Phase.ISSUED)

    async def active_ids(self, *, now: datetime) -> tuple[int, ...]:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("An access observation needs an aware timestamp")
        grants = await self.current_grants()
        # A real empty grant history is an empty new-trial population. A failed
        # observation for existing grants is an error, never a successful zero.
        if not grants:
            return ()
        clients = {client.id: client for client in await observe_clients(self.panel)}
        return tuple(
            grant.telegram_id
            for grant in grants
            if (client := clients.get(grant.client_id or 0)) is not None
            and owned(client, grant)
            and client.enable
            and (client.expiry <= 0 or client.expiry > int(now.timestamp()))
        )
