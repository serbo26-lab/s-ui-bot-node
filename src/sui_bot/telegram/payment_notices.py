"""Admin-only payment exceptions. Delivery never authorizes a financial action."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.payments.problems import Status, statuses
from sui_bot.quantities import decimal_ratio
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import from_timestamp
from sui_bot.telegram.content import text_methods
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.runner import DeliveryRunner

SCOPE = "payment.attention"
OPEN = "payment:open:"
REMINDER = timedelta(hours=6)


@dataclass(frozen=True)
class Previous:
    job: str
    reason: str
    at: datetime
    pending: bool
    notified: bool
    sequence: int


async def previous(db: Database, actor: int) -> dict[str, Previous]:
    async with db.connect() as conn:
        rows = await conn.execute_fetchall(
            """SELECT j.reference,j.id,j.created_at,
                EXISTS(SELECT 1 FROM telegram_delivery_steps s WHERE s.job_id=j.id
                       AND s.phase IN ('ready','inflight')),
                EXISTS(SELECT 1 FROM telegram_delivery_steps s WHERE s.job_id=j.id
                       AND s.phase='done')
                FROM telegram_delivery_jobs j WHERE j.scope=? AND j.recipient_id=?
                ORDER BY j.rowid""",
            (SCOPE, actor),
        )
    result: dict[str, Previous] = {}
    for ref, job, at, pending, sent in rows:
        order, _, reason, index = ref.split(".")
        prior = result.get(order)
        notified = bool(sent or (prior and prior.notified and prior.reason != "applied"))
        result[order] = Previous(
            job, reason, from_timestamp(at), bool(pending), notified, int(index)
        )
    return result


def due(status: Status, last: Previous | None, now: datetime) -> bool:
    if last and status.reason == last.reason:
        return last.pending or (status.reason != "applied" and now >= last.at + REMINDER)
    if status.reason == "applied":
        return bool(last and last.notified)
    return True


def batch(current: dict[str, Status], history: dict[str, Previous], now: datetime) -> list[Status]:
    ready = [s for s in current.values() if due(s, history.get(s.order), now)]
    # Send new incidents first, then earlier reminders before later ones.
    ready.sort(
        key=lambda s: (s.order in history, history[s.order].at if s.order in history else now)
    )
    return ready[:8]


class PaymentNotices(PeriodicWorker):
    def __init__(
        self,
        bot: Bot,
        db: Database,
        copy: SqlCopy,
        administrators: tuple[int, ...],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.db, self.copy, self.administrators = db, copy, administrators
        self.clock = clock
        self.repo = DeliveryRepository(db)
        self.runner = DeliveryRunner(bot, self.repo, self.eligible, clock=clock)
        super().__init__(
            self.deliver, name="payment-attention", interval=30, logger=logging.getLogger(__name__)
        )

    async def eligible(self, job: Job) -> bool:
        if job.scope != SCOPE or job.recipient_id not in self.administrators:
            return False
        order, actor, reason, _ = job.reference.split(".")
        current = (await statuses(self.db, self.clock(), order)).get(order)
        return actor == str(job.recipient_id) and current is not None and current.reason == reason

    async def deliver(self) -> None:
        now = self.clock()
        histories = {actor: await previous(self.db, actor) for actor in self.administrators}
        watch = tuple(
            key
            for history in histories.values()
            for key, last in history.items()
            if last.reason != "applied" or last.pending
        )
        current = await statuses(self.db, now, watch=watch)
        for actor, history in histories.items():
            for status in batch(current, history, now):
                await self.notify(actor, status, history.get(status.order), now)

    async def notify(
        self, actor: int, status: Status, last: Previous | None, now: datetime
    ) -> None:
        if last and last.reason == status.reason and last.pending:
            await self.runner.next(last.job)
            return
        reason, order = status.reason, status.order
        text = await self.copy.fill(
            "payment.notice",
            order=order[:8],
            owner=str(status.owner),
            kind=await self.copy.text("history." + status.kind),
            amount=decimal_ratio(status.amount_minor, 100, 2),
            reason=await self.copy.text("payment.notice." + reason),
        )
        button = InlineKeyboardButton(
            text=await self.copy.text("payment.notice.open"), callback_data=OPEN + order
        )
        methods = text_methods(
            actor, text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]])
        )
        reference = f"{order}.{actor}.{reason}.{last.sequence + 1 if last else 1}"
        job = await self.repo.enqueue(SCOPE, reference, actor, [*methods], now=now)
        await self.runner.next(job.id)
