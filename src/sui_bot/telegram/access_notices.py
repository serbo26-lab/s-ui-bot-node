"""Plan delivery separately from execution and use the shared ambiguous-send ledger."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.catalog.checkout_views import applied_copy_key
from sui_bot.telegram.content import text_methods
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.runner import DeliveryRunner

SCOPE = "access.executed"
OPEN = "access:current"
PENDING = (
    "n.state IN ('pending','claimed') AND NOT EXISTS ("
    "SELECT 1 FROM payment_adjustments p WHERE p.order_id=n.order_id AND p.state='full')"
)


class AccessNotices(PeriodicWorker):
    def __init__(
        self, bot: Bot, db: Database, copy: SqlCopy, allowed: Callable[[int], bool]
    ) -> None:
        self.db, self.copy, self.allowed = db, copy, allowed
        self.repository = DeliveryRepository(db)
        self.runner = DeliveryRunner(bot, self.repository, self.eligible)
        self.after = ""
        super().__init__(
            self.deliver, name="access-notice", interval=30, logger=logging.getLogger(__name__)
        )

    async def eligible(self, job: Job) -> bool:
        if job.scope != SCOPE or not self.allowed(job.recipient_id):
            return False
        async with (
            self.db.connect() as conn,
            conn.execute(
                "SELECT 1 FROM delivery_notices n JOIN commercial_orders o ON o.id=n.order_id "
                "JOIN customers c ON c.customer_ref=o.customer_ref "
                "WHERE n.order_id=? AND c.telegram_id=? AND " + PENDING,
                (job.reference, job.recipient_id),
            ) as cursor,
        ):
            return await cursor.fetchone() is not None

    async def deliver(self) -> None:
        async with (
            self.db.connect() as conn,
            conn.execute(
                "SELECT n.order_id,c.telegram_id,j.id,o.kind FROM delivery_notices n "
                "JOIN commercial_orders o ON o.id=n.order_id "
                "JOIN customers c ON c.customer_ref=o.customer_ref "
                "LEFT JOIN telegram_delivery_jobs j ON j.scope=? AND j.reference=n.order_id "
                "WHERE n.order_id>? AND " + PENDING + " ORDER BY 1 LIMIT 8",
                (SCOPE, self.after),
            ) as cursor,
        ):
            rows = tuple(await cursor.fetchall())
        for order, actor, job, kind in rows:
            self.after = order
            if not self.allowed(actor):
                continue
            if job is None:
                job = await self.plan(order, actor, kind)
            result = await self.runner.next(job)
            state = {"done": "sent", "failed": "uncertain", "ambiguous": "uncertain"}.get(
                result.phase, "claimed"
            )
            stamp = to_timestamp(datetime.now(UTC))
            async with self.db.transaction() as conn:
                await conn.execute(
                    "UPDATE delivery_notices SET state=?,claimed_at=coalesce(claimed_at,?),"
                    "finished_at=? WHERE order_id=? AND state IN ('pending','claimed')",
                    (state, stamp, None if state == "claimed" else stamp, order),
                )
        if len(rows) < 8:
            self.after = ""

    async def plan(self, order: str, actor: int, kind: str) -> str:
        button = InlineKeyboardButton(
            text=await self.copy.text("menu.subscriptions"), callback_data=OPEN
        )
        methods = text_methods(
            actor,
            await self.copy.content.get(applied_copy_key(kind)),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]),
        )
        job = await self.repository.enqueue(SCOPE, order, actor, [*methods], now=datetime.now(UTC))
        return job.id
