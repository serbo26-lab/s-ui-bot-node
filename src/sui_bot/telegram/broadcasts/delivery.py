"""Frozen recipient work reuses shared receipts, lease fencing and bounded recovery."""

from collections.abc import Awaitable, Callable
from datetime import datetime

import aiosqlite
from aiogram import Bot

from sui_bot.broadcasts import store
from sui_bot.broadcasts.models import BroadcastUnavailable, Form
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.broadcasts.messages import plan
from sui_bot.telegram.delivery import store as deliveries
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.runner import DeliveryRunner, utc_now


class BroadcastDeliveries:
    def __init__(
        self,
        bot: Bot,
        database: Database,
        administrator: Callable[[int], bool],
        allowed: Callable[[int], Awaitable[bool]],
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.database, self.administrator, self.allowed, self.clock = (
            database,
            administrator,
            allowed,
            clock,
        )
        self.repository = DeliveryRepository(database)
        self.runner = DeliveryRunner(bot, self.repository, self.eligible, clock=clock)

    async def queue(self, connection: aiosqlite.Connection, form: Form, now: datetime) -> None:
        if form.body is None or form.selection is None or not self.administrator(form.actor_id):
            raise BroadcastUnavailable()
        for recipient in form.selection.recipients:
            if self.administrator(recipient):
                raise BroadcastUnavailable()
            job = await deliveries.enqueue(
                connection,
                store.SCOPE,
                form.id + ":" + str(recipient),
                recipient,
                plan(recipient, form.body, form.buttons),
                now,
            )
            await connection.execute(
                "INSERT INTO broadcast_recipients(form_id,telegram_id,delivery_job) VALUES(?,?,?)",
                (form.id, recipient, job.id),
            )

    async def eligible(self, job: Job) -> bool:
        if job.scope == store.PREVIEW:
            return await self._preview_allowed(job)
        if job.scope != store.SCOPE:
            return False
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT f.actor_id,f.audience,"
                "COALESCE(c.message_unreachable_at,0)>"
                "MAX(COALESCE(c.last_seen_at,0),COALESCE(c.message_reachable_at,0)) AS unreachable "
                "FROM broadcast_recipients r "
                "JOIN broadcast_forms f ON f.id=r.form_id "
                "LEFT JOIN customers c ON c.telegram_id=r.telegram_id "
                "WHERE r.delivery_job=? AND r.telegram_id=? AND f.phase='saved'",
                (job.id, job.recipient_id),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return (
            row is not None
            and not (row["audience"] == "all_known" and row["unreachable"])
            and self.administrator(row[0])
            and not self.administrator(job.recipient_id)
            and await self.allowed(job.recipient_id)
        )

    async def _preview_allowed(self, job: Job) -> bool:
        if not self.administrator(job.recipient_id):
            return False
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT 1 FROM broadcast_forms f JOIN input_contexts i ON i.reference=f.id "
                "WHERE f.preview_job=? AND f.actor_id=? AND f.phase='preview' AND f.expires_at>? "
                "AND i.actor_id=f.actor_id AND i.feature=? AND i.expires_at>? AND i.awaiting=0",
                (
                    job.id,
                    job.recipient_id,
                    to_timestamp(self.clock()),
                    store.FEATURE,
                    to_timestamp(self.clock()),
                ),
            ) as cursor,
        ):
            return await cursor.fetchone() is not None

    async def advance(self, job_id: str) -> Job:
        current = await self.repository.recover(job_id, now=self.clock())
        if current.scope not in {store.SCOPE, store.PREVIEW}:
            raise BroadcastUnavailable()
        if not await self.eligible(current):
            async with self.database.transaction() as connection:
                await deliveries.discard_unstarted(connection, job_id, "access_revoked")
            return await self.repository.get(job_id)
        # A long native message can span several requests. A pending/uncertain
        # response stops this loop; subsequent workers use the same receipts.
        for _ in range(16 if current.scope == store.PREVIEW else 1):
            updated = await self.runner.next(job_id)
            if updated.phase != "ready" or updated.completed_steps <= current.completed_steps:
                return updated
            current = updated
        return current

    async def tick(self) -> None:
        for scope in (store.PREVIEW, store.SCOPE):
            for job_id in await self.repository.due(scope, now=self.clock(), limit=16):
                await self.advance(job_id)
