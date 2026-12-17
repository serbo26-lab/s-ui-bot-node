"""One private staff alert per durable adjustment and current administrator."""

import logging
from datetime import UTC, datetime

from aiogram import Bot

from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.quantities import decimal_ratio
from sui_bot.storage.database import Database
from sui_bot.telegram.content import text_methods
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.runner import DeliveryRunner

SCOPE = "payment.adjustment"


class RefundNotices(PeriodicWorker):
    def __init__(
        self, bot: Bot, db: Database, copy: SqlCopy, administrators: tuple[int, ...]
    ) -> None:
        self.db, self.copy, self.administrators = db, copy, administrators
        self.repo = DeliveryRepository(db)
        self.runner = DeliveryRunner(bot, self.repo, self.eligible)
        super().__init__(
            self.deliver,
            name="payment-adjustments",
            interval=60,
            logger=logging.getLogger(__name__),
        )

    async def eligible(self, job: Job) -> bool:
        return job.scope == SCOPE and job.recipient_id in self.administrators

    async def deliver(self) -> None:
        for actor in self.administrators:
            async with (
                self.db.connect() as conn,
                conn.execute(
                    "SELECT a.id,a.order_id,a.state,a.cumulative,j.id FROM payment_adjustments a "
                    "LEFT JOIN telegram_delivery_jobs j ON j.scope=? AND j.reference=a.id||'.'||? "
                    "WHERE j.id IS NULL OR EXISTS(SELECT 1 FROM telegram_delivery_steps s "
                    "WHERE s.job_id=j.id AND s.phase IN ('ready','inflight')) "
                    "ORDER BY a.id LIMIT 8",
                    (SCOPE, actor),
                ) as cur,
            ):
                rows = await cur.fetchall()
            for index, order, state, total, job in rows:
                if job is None:
                    text = await self.copy.fill(
                        "refund.alert",
                        order=order,
                        state=await self.copy.text("refund." + state),
                        total=decimal_ratio(total, 100, 2),
                    )
                    saved = await self.repo.enqueue(
                        SCOPE,
                        f"{index}.{actor}",
                        actor,
                        [*text_methods(actor, text)],
                        now=datetime.now(UTC),
                    )
                    job = saved.id
                await self.runner.next(job)
