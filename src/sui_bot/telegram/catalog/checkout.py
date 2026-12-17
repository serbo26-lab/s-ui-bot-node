"""Bind confirmation and provider payment cards to private, current navigation."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message
from pydantic import TypeAdapter

from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.models import CatalogKey, CatalogUnavailable
from sui_bot.features.models import FeatureUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.monitoring.events import Observations
from sui_bot.monitoring.models import Event
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.orders.checkout.models import PurchaseUnavailable
from sui_bot.orders.checkout.payment import PurchasePayments
from sui_bot.orders.checkout.reviews import PurchaseReviews
from sui_bot.orders.checkout.service import PurchaseCheckout
from sui_bot.orders.closure.models import OrderClosureUnsafe
from sui_bot.orders.closure.service import LocalOrderClosure
from sui_bot.orders.models import ActiveOrderConflict, OrderDisabled, OrderUnavailable
from sui_bot.payments.issuance.models import InvoiceConflict, InvoiceUnavailable
from sui_bot.payments.models import PaymentReader
from sui_bot.payments.reading.models import FinancialOrder
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.catalog.checkout_views import (
    PAYMENT,
    REVIEW,
    CheckoutViews,
    PaymentParams,
    ReviewParams,
)
from sui_bot.telegram.catalog.preview import SALE_CARD, PreviewParams, PreviewViews
from sui_bot.telegram.content import send_text
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher

PERIOD_KEY = TypeAdapter(CatalogKey)


@dataclass(frozen=True)
class CheckoutServices:
    purchase: PurchaseCheckout
    payments: PurchasePayments
    reader: PaymentReader | None = None


class CheckoutController:
    def __init__(
        self,
        services: CheckoutServices,
        preview: PreviewViews,
        publisher: ScreenPublisher,
        allowed: Callable[[int], bool],
        locks: ActorLocks,
    ) -> None:
        self.services, self.preview, self.publisher = services, preview, publisher
        self.restore_access: Callable[[View, int], Awaitable[None]] | None = None
        self.views = CheckoutViews(preview.copy)
        self.reviews = PurchaseReviews(publisher.navigation.database)
        self.allowed, self.locks = allowed, locks

    async def begin(self, action: ResolvedAction, message_id: int) -> str | None:
        origin = action.view
        if origin.state.route != SALE_CARD or not self.allowed(origin.actor_id):
            raise NavigationUnavailable()
        params = PreviewParams.model_validate(origin.state.params)
        period_key = PERIOD_KEY.validate_python(action.params.get("period_key"))
        try:
            proposal = await self.services.purchase.preview(origin, params.key, period_key)
        except ActiveOrderConflict as error:
            current = await self.services.payments.read(origin.actor_id, error.order_id)
            await self.show_order(
                current, origin.actor_id, message_id=message_id, parent=origin.token
            )
            return None
        except (
            PurchaseUnavailable,
            CatalogUnavailable,
            GroupUnavailable,
            PanelError,
            OrderDisabled,
            FeatureUnavailable,
        ):
            return await self.views.copy.text("checkout.review_unavailable")
        now = datetime.now(UTC)
        await self.reviews.save(origin, proposal, now=now)
        if action.source_update_id is not None:
            await Observations(self.publisher.navigation.database).record(
                Event.PURCHASE_PREVIEW, origin.actor_id, action.source_update_id, now=now
            )
        await self.publisher.show(
            origin.actor_id,
            await self.views.review(proposal),
            now=now,
            parent_token=origin.token,
            message_id=message_id,
        )
        return None

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        if not self.allowed(view.actor_id) or view.state.route not in {PAYMENT, REVIEW}:
            raise NavigationUnavailable()
        if action.name in {"back", "close"}:
            await self.leave(action, data, message_id)
        elif view.state.route == REVIEW and action.name == "confirm":
            return await self.confirm(action, message_id)
        elif view.state.route == PAYMENT and action.name == "abandon":
            order_id = PaymentParams.model_validate(view.state.params).order_id
            try:
                await LocalOrderClosure(self.services.payments.database).abandon(
                    view.actor_id, order_id, now=datetime.now(UTC)
                )
            except OrderClosureUnsafe, OrderUnavailable:
                raise NavigationUnavailable() from None
            await self.update_payment(action, message_id)
        elif view.state.route == PAYMENT and action.name in {"issue", "refresh"}:
            await self.update_payment(action, message_id)
        else:
            raise NavigationUnavailable()
        return None

    async def leave(self, action: ResolvedAction, data: str, message_id: int) -> None:
        actor, now = action.view.actor_id, datetime.now(UTC)
        if action.name == "close":
            await self.publisher.close(data, actor, message_id, now=now, administrator=False)
            return
        origin = await self.publisher.navigation.parent(data, actor, actor, message_id, now=now)
        if origin.state.route != SALE_CARD and self.restore_access:
            await self.restore_access(origin, message_id)
            return
        if origin.state.route != SALE_CARD or origin.parent_token is None:
            raise NavigationUnavailable()
        try:
            screen = await self.preview.build(
                PreviewParams.model_validate(origin.state.params), sale_only=True, purchasing=True
            )
        except CatalogUnavailable, FeatureUnavailable:
            await send_text(
                self.publisher.bot,
                actor,
                await self.views.copy.content.get("catalog.public.changed"),
            )
            return
        await self.publisher.show(
            actor, screen, now=now, parent_token=origin.parent_token, message_id=message_id
        )

    async def confirm(self, action: ResolvedAction, message_id: int) -> str | None:
        review, now = action.view, datetime.now(UTC)
        params = ReviewParams.model_validate(review.state.params)
        proposal = await self.reviews.load(review, params.request_key, now=now)
        origin = await self.publisher.navigation.origin(
            proposal.origin_token, review.actor_id, review.chat_id, now=now
        )
        try:
            order = await self.services.purchase.confirm(origin, proposal, review=review)
        except (
            PurchaseUnavailable,
            CatalogUnavailable,
            GroupUnavailable,
            PanelError,
            OrderDisabled,
            ActiveOrderConflict,
            FeatureUnavailable,
        ):
            return await self.views.copy.text("checkout.review_changed")
        if action.source_update_id is not None:
            await Observations(self.publisher.navigation.database).record(
                Event.PURCHASE_PAYMENT, review.actor_id, action.source_update_id, now=now
            )
        current = await self.issue(order.id, review.actor_id)
        await self.show_order(current, review.actor_id, message_id=message_id, parent=origin.token)
        return None

    async def issue(self, order_id: str, actor: int) -> FinancialOrder:
        try:
            return await self.services.payments.issue(
                actor, order_id, await self.views.copy.text("checkout.invoice_description")
            )
        except (
            OrderDisabled,
            ActiveOrderConflict,
            InvoiceConflict,
            InvoiceUnavailable,
            FeatureUnavailable,
        ):
            return await self.services.payments.read(actor, order_id)

    async def update_payment(self, action: ResolvedAction, message_id: int) -> None:
        view = action.view
        order_id = PaymentParams.model_validate(view.state.params).order_id
        if action.name == "issue":
            current = await self.issue(order_id, view.actor_id)
        else:
            current = await self.services.payments.refresh(view.actor_id, order_id)
        await self.show_order(
            current, view.actor_id, message_id=message_id, parent=view.parent_token
        )

    async def show_order(
        self, current: FinancialOrder, actor: int, *, message_id: int | None, parent: str | None
    ) -> None:
        now = datetime.now(UTC)
        screen = await self.views.payment(current, now=now, back=parent is not None)
        await self.publisher.show(
            actor, screen, now=now, message_id=message_id, parent_token=parent
        )

    async def open_payment(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is None or not self.allowed(actor.id):
            return
        async with self.locks.hold(actor.id):
            try:
                active = await self.services.payments.active(actor.id)
            except OrderUnavailable:
                active = None
            if active is not None:
                await self.show_order(active, actor.id, message_id=None, parent=None)
            else:
                copy = await self.views.copy.content.get("checkout.no_open_order")
                await send_text(self.publisher.bot, actor.id, copy)


def router(controller: CheckoutController) -> Router:
    result = Router(name="customer_checkout")
    result.message.filter(F.chat.type == "private")
    result.message.register(controller.open_payment, Command("payment"))
    return result
