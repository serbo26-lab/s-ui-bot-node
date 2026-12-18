"""Owner-scoped purchase invoices reuse the existing one-send payment service."""

from collections.abc import Callable
from contextlib import suppress
from datetime import datetime
from uuid import UUID

from sui_bot.integrations.platega.creation import checkout_url
from sui_bot.integrations.platega.models import identifier
from sui_bot.orders.checkout.service import utc_now
from sui_bot.orders.models import OrderKind, OrderUnavailable
from sui_bot.payments.issuance.models import (
    CreationPhase,
    CreationUncertain,
    InvoiceParameters,
)
from sui_bot.payments.issuance.service import InvoiceIssuer
from sui_bot.payments.reading.models import FinancialOrder, PaymentKnowledge
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.payments.reconciliation.queue import MIN_GAP
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.users.store import reference_for_actor


def can_request(value: FinancialOrder) -> bool:
    return (
        (value.order.snapshot.kind == OrderKind.PURCHASE or value.reviewed_change)
        and value.manual_at is None
        and value.held
        and value.closure is None
        and value.knowledge == PaymentKnowledge.NOT_REQUESTED
        and value.order.snapshot.charge.amount_minor > 0
        and (value.creation is None or value.creation.phase == CreationPhase.PREPARED)
    )


class PurchasePayments:
    def __init__(
        self,
        database: Database,
        issuer: InvoiceIssuer,
        merchant_id: UUID,
        return_url: str,
        wake: Callable[[UUID], None],
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.database, self.issuer, self.clock = database, issuer, clock
        self.orders = FinancialOrders(database)
        self.merchant_id, self.return_url = identifier(merchant_id), checkout_url(return_url)
        self.wake = wake

    async def active(self, actor_id: int) -> FinancialOrder | None:
        return await self.orders.active(await self.customer(actor_id))

    async def customer(self, actor_id: int) -> str:
        async with self.database.connect() as connection:
            owner = await reference_for_actor(connection, actor_id)
        if owner is None:
            raise OrderUnavailable()
        return owner

    async def read(self, actor_id: int, order_id: str) -> FinancialOrder:
        return await self.orders.get(order_id, await self.customer(actor_id))

    async def issue(self, actor_id: int, order_id: str, description: str) -> FinancialOrder:
        current = await self.read(actor_id, order_id)
        if not can_request(current):
            return current
        order = current.order
        if current.creation is None:
            await self.issuer.intents.prepare(
                order.id,
                order.customer_ref,
                InvoiceParameters(self.merchant_id, description, self.return_url, self.return_url),
                now=self.clock(),
            )
        with suppress(CreationUncertain):
            await self.issuer.issue(order.id, order.customer_ref)
        return await self.read(actor_id, order_id)

    async def check(self, current: FinancialOrder) -> None:
        if current.reference is None or current.reference.expected.merchant_id != self.merchant_id:
            raise OrderUnavailable()
        transaction = current.reference.expected.transaction_id
        now = to_timestamp(self.clock())
        gap = int(MIN_GAP.total_seconds() * 1_000_000)
        async with self.database.transaction() as conn:
            await conn.execute(
                "UPDATE platega_reconciliation_signals SET "
                "requested_generation=requested_generation+1,requested_at=max(requested_at,?),"
                "next_attempt_at=min(next_attempt_at,max(?,coalesce(last_finished_at+?,?))) "
                "WHERE merchant_id=? AND transaction_id=? "
                "AND (requested_generation=completed_generation OR "
                "lease_generation=requested_generation)",
                (now, now, gap, now, str(self.merchant_id), str(transaction)),
            )
        self.wake(transaction)

    async def refresh(self, actor_id: int, order_id: str) -> FinancialOrder:
        current = await self.read(actor_id, order_id)
        if current.reference is not None and current.receipt is None:
            await self.check(current)
        return current
