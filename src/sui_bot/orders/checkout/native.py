"""Correlate the latest new grant with a complete directory and a fresh card."""

import aiosqlite

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.integrations.panel.native.trial_conversion import trial_fingerprint
from sui_bot.orders.access.review import require_idle
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.application.service import PurchasePanel
from sui_bot.orders.checkout.models import PurchaseProposal, PurchaseUnavailable, RetainedTrial
from sui_bot.orders.targets import TrialWindow
from sui_bot.referrals.service import summary
from sui_bot.storage.database import Database
from sui_bot.subscriptions.markers import paid_markers
from sui_bot.subscriptions.reading import observe_clients
from sui_bot.trials import store
from sui_bot.trials.models import Grant, Phase, TrialUnavailable, has_owner
from sui_bot.trials.reading import owned, same_identity


async def issued(connection: aiosqlite.Connection, actor: int, panel_key: str) -> Grant | None:
    try:
        grant = await store.latest(connection, actor, panel_key)
    except TrialUnavailable:
        raise PurchaseUnavailable() from None
    if grant and (grant.phase != Phase.ISSUED or not has_owner(grant.target.desc, actor)):
        raise PurchaseUnavailable()
    return grant


class NativeAdmission:
    def __init__(self, database: Database, panel: PurchasePanel, panel_key: str) -> None:
        self.database, self.panel, self.panel_key = database, panel, panel_key

    def require_available(self, panel_key: str, *, convert_trial: bool) -> None:
        operation = self.panel.convert_trial if convert_trial else self.panel.create_client
        if panel_key != self.panel_key or not callable(operation):
            raise PurchaseUnavailable()

    async def observe_trial(self, customer_ref: str, panel_key: str) -> RetainedTrial | None:
        if panel_key != self.panel_key:
            raise PurchaseUnavailable()
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            async with connection.execute(
                "SELECT telegram_id FROM customers WHERE customer_ref=?", (customer_ref,)
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                raise PurchaseUnavailable()
            actor = int(row[0])
            grant = await issued(connection, actor, panel_key)
            policy = await store.settings(connection)
        clients = await observe_clients(self.panel)
        if grant is None:
            return None
        candidates = [c for c in clients if c.id == grant.client_id or c.name == grant.target.name]
        if not candidates:
            return None
        if len(candidates) != 1:
            raise PurchaseUnavailable()
        listed = candidates[0]
        if not same_identity(listed, grant):
            raise PurchaseUnavailable()
        card = await self.panel.client(listed.id)
        if (listed.id, listed.created_at, listed.name, listed.desc, listed.expiry) != (
            card.id,
            card.created_at,
            card.name,
            card.desc,
            card.expiry,
        ):
            raise PurchaseUnavailable()
        if not owned(card, grant):
            plans = await CatalogMarkers(self.database).read()
            markers = paid_markers(card.desc, {item.marker: item.offer_key for item in plans})
            if markers is not None and markers.telegram_id == actor:
                return None
            raise PurchaseUnavailable()
        return RetainedTrial(
            customer_ref=customer_ref,
            panel_key=panel_key,
            client_id=card.id,
            client_name=card.name,
            window=TrialWindow(
                client_fingerprint=trial_fingerprint(card),
                expiry=card.expiry,
                retention_days=policy.retention_days,
            ),
        )

    async def fence(
        self, connection: aiosqlite.Connection, actor: int, proposal: PurchaseProposal
    ) -> None:
        grant = await issued(connection, actor, self.panel_key)
        trial = proposal.trial
        if trial:
            try:
                await require_idle(connection, self.panel_key, trial.client_id)
            except ApplicationUnavailable:
                raise PurchaseUnavailable() from None
        if trial and (
            not grant
            or grant.native_created_at is None
            or grant.client_id != trial.client_id
            or grant.target.name != trial.client_name
        ):
            raise PurchaseUnavailable()
        current = (await summary(connection, actor)).charge(proposal.charge.base_minor)
        if current != proposal.charge:
            raise PurchaseUnavailable()
