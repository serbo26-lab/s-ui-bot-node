"""Prepare and revalidate a purchase before atomically reserving its immutable order."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.group_facts import REFERENCE, verified_group
from sui_bot.catalog.models import CatalogUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.models import AccessProfile, SubscriptionSummary
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.orders import store as orders
from sui_bot.orders.checkout import local, remote
from sui_bot.orders.checkout.models import (
    PurchasePricing,
    PurchaseProposal,
    PurchaseReader,
    PurchaseSelection,
    PurchaseUnavailable,
)
from sui_bot.orders.models import ActiveOrderConflict, Charge, Order, OrderDisabled
from sui_bot.storage.database import Database


def utc_now() -> datetime:
    return datetime.now(UTC)


class PurchaseCheckout:
    def __init__(
        self,
        database: Database,
        reader: PurchaseReader,
        panel_id: str,
        pricing: PurchasePricing,
        allowed: Callable[[int], bool],
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.database, self.reader, self.pricing = database, reader, pricing
        self.panel_id, self.allowed, self.clock = (
            REFERENCE.validate_python(panel_id),
            allowed,
            clock,
        )

    async def facts(
        self, selected: PurchaseSelection
    ) -> tuple[AccessProfile, SubscriptionSummary | None, Charge]:
        if selected.binding.panel_id != self.panel_id:
            raise PurchaseUnavailable()
        profile = await verified_group(self.reader, self.panel_id, selected.binding.profile_id)
        trial = await remote.retained_trial(self.reader, selected.customer_ref, self.panel_id)
        await remote.require_command(self.reader, self.panel_id, trial is not None)
        quoted = await self.pricing.charge(selected.customer_ref, selected.period.terms.price_minor)
        charge = Charge.model_validate_json(quoted.model_dump_json())
        if charge.base_minor != selected.period.terms.price_minor:
            raise PurchaseUnavailable()
        return profile, trial, charge

    async def preview(self, origin: View, offer_key: str, period_key: str) -> PurchaseProposal:
        if not self.allowed(origin.actor_id):
            raise PurchaseUnavailable()
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            selected = await local.select(connection, origin, offer_key, period_key, self.clock())
        profile, trial, charge = await self.facts(selected)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            checked = await local.select(connection, origin, offer_key, period_key, self.clock())
        if checked != selected:
            raise PurchaseUnavailable()
        return PurchaseProposal(
            request_key=uuid4().hex,
            origin_token=origin.token,
            expires_at=origin.expires_at,
            selection=selected,
            profile=profile,
            trial=trial,
            charge=charge,
        )

    async def confirm(self, origin: View, proposal: PurchaseProposal) -> Order:
        if not self.allowed(origin.actor_id) or origin.token != proposal.origin_token:
            raise NavigationUnavailable()
        saved = await self.replay(origin, proposal)
        if saved is not None:
            return saved
        try:
            return await self._confirm(origin, proposal)
        except (
            PanelError,
            PurchaseUnavailable,
            CatalogUnavailable,
            ActiveOrderConflict,
            OrderDisabled,
            GroupUnavailable,
            NavigationUnavailable,
        ):
            saved = await self.replay(origin, proposal)
            if saved is not None:
                return saved
            raise

    async def replay(self, origin: View, proposal: PurchaseProposal) -> Order | None:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            if await local.customer(connection, origin) != proposal.selection.customer_ref:
                raise PurchaseUnavailable()
            return await orders.replay(
                connection,
                proposal.selection.customer_ref,
                proposal.request_key,
                proposal.snapshot(),
            )

    async def _confirm(self, origin: View, proposal: PurchaseProposal) -> Order:
        purchased = proposal.snapshot()
        customer = proposal.selection.customer_ref
        await self.check_selection(origin, proposal)
        current = await self.facts(proposal.selection)
        if current != (proposal.profile, proposal.trial, proposal.charge):
            raise PurchaseUnavailable()
        async with self.database.transaction() as connection:
            saved = await orders.replay(connection, customer, proposal.request_key, purchased)
            if saved is not None:
                return saved
            selected = await local.select(
                connection, origin, purchased.offer_key, purchased.period_key, self.clock()
            )
            if selected != proposal.selection:
                raise PurchaseUnavailable()
            return await orders.reserve(
                connection, customer, proposal.request_key, purchased, now=self.clock()
            )

    async def check_selection(self, origin: View, proposal: PurchaseProposal) -> None:
        if self.clock() >= proposal.expires_at:
            raise PurchaseUnavailable()
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            selected = await local.select(
                connection,
                origin,
                proposal.selection.offer.key,
                proposal.selection.period.key,
                self.clock(),
            )
        if selected != proposal.selection:
            raise PurchaseUnavailable()
