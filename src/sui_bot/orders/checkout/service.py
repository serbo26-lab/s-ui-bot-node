"""Prepare and revalidate a purchase before atomically reserving its immutable order."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import uuid4

import aiosqlite

from sui_bot import warp_access
from sui_bot.catalog.binding.models import GroupReader, GroupUnavailable
from sui_bot.catalog.group_facts import REFERENCE, verified_group
from sui_bot.catalog.models import CatalogUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.orders import store as orders
from sui_bot.orders.checkout import local, remote
from sui_bot.orders.checkout.models import (
    PurchaseAdmission,
    PurchasePricing,
    PurchaseProposal,
    PurchaseSelection,
    PurchaseUnavailable,
    RetainedTrial,
)
from sui_bot.orders.checkout.native import issued
from sui_bot.orders.models import ActiveOrderConflict, Charge, Order, OrderDisabled
from sui_bot.orders.targets import TrialWindow
from sui_bot.storage.database import Database


def utc_now() -> datetime:
    return datetime.now(UTC)


class PurchaseCheckout:
    def __init__(
        self,
        database: Database,
        reader: GroupReader,
        panel_key: str,
        pricing: PurchasePricing,
        allowed: Callable[[int], bool],
        *,
        admission: PurchaseAdmission,
        fence: Callable[[aiosqlite.Connection, int, PurchaseProposal], Awaitable[None]]
        | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.database, self.reader, self.pricing = database, reader, pricing
        self.fence = fence
        self.admission = admission
        self.panel_key, self.allowed, self.clock = (
            REFERENCE.validate_python(panel_key),
            allowed,
            clock,
        )

    async def facts(
        self, selected: PurchaseSelection
    ) -> tuple[NativeGroupFacts, RetainedTrial | None, Charge, TrialWindow | None]:
        if selected.binding.panel_key != self.panel_key:
            raise PurchaseUnavailable()
        group = await verified_group(
            self.reader,
            self.panel_key,
            selected.binding.group_name,
            self.database,
            "plan:" + selected.binding.offer_key,
        )
        if not group.ready:
            raise PurchaseUnavailable()
        await warp_access.validate(
            self.database, self.reader, self.panel_key, "plan:" + selected.binding.offer_key
        )
        trial, expired = await remote.retained_trial(
            self.admission, selected.customer_ref, self.panel_key, self.clock()
        )
        self.admission.require_available(self.panel_key, convert_trial=trial is not None)
        quoted = await self.pricing.charge(selected.customer_ref, selected.period.terms.price_minor)
        charge = Charge.model_validate(quoted.model_dump(mode="python"))
        if charge.base_minor != selected.period.terms.price_minor:
            raise PurchaseUnavailable()
        return group, trial, charge, expired

    async def preview(self, origin: View, offer_key: str, period_key: str) -> PurchaseProposal:
        if not self.allowed(origin.actor_id):
            raise PurchaseUnavailable()
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            selected = await local.select(connection, origin, offer_key, period_key, self.clock())
        group, trial, charge, expired = await self.facts(selected)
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
            group=group,
            trial=trial,
            charge=charge,
            expired_trial=expired,
        )

    async def confirm(
        self, origin: View, proposal: PurchaseProposal, *, review: View | None = None
    ) -> Order:
        if not self.allowed(origin.actor_id) or origin.token != proposal.origin_token:
            raise NavigationUnavailable()
        authorization = origin if review is None else review
        if review is not None:
            await self.require_review(origin, review)
        saved = await self.replay(origin, proposal)
        if saved is not None:
            return saved
        try:
            return await self._confirm(authorization, proposal)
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

    async def require_review(self, origin: View, review: View) -> None:
        if (
            review.parent_token != origin.token
            or review.actor_id != origin.actor_id
            or review.chat_id != origin.chat_id
            or review.message_id != origin.message_id
            or review.requires_admin != origin.requires_admin
        ):
            raise NavigationUnavailable()
        async with self.database.connect() as connection:
            await require_current(connection, review, now=self.clock())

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
        async with self.database.connect() as connection:
            grant = await issued(connection, origin.actor_id, self.panel_key)
        current = await self.facts(proposal.selection)
        if current != (proposal.group, proposal.trial, proposal.charge, proposal.expired_trial):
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
            if not self.allowed(origin.actor_id) or grant != await issued(
                connection, origin.actor_id, self.panel_key
            ):
                raise PurchaseUnavailable()
            if self.fence is not None:
                await self.fence(connection, origin.actor_id, proposal)
            now = self.clock()
            await remote.require_window(connection, proposal, now)
            return await orders.reserve(
                connection, customer, proposal.request_key, purchased, now=now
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
