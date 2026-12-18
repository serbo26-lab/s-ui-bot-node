"""Freeze one confirmed text send and reuse the shared ambiguity-aware Telegram runner."""

from collections.abc import Callable
from datetime import datetime

import aiosqlite
from aiogram import Bot

from sui_bot.direct_messages.capture import text_problem
from sui_bot.direct_messages.models import DirectMessageUnavailable, Form
from sui_bot.direct_messages.store import SCOPE
from sui_bot.storage.database import Database
from sui_bot.telegram.content import text_methods
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import DeliveryUnavailable, Job
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.requests import freeze
from sui_bot.telegram.delivery.runner import DeliveryRunner, utc_now


class DirectDeliveries:
    def __init__(
        self,
        bot: Bot,
        database: Database,
        administrator: Callable[[int], bool],
        *,
        recipient_allowed: Callable[[int], bool],
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.database, self.administrator, self.clock = database, administrator, clock
        self.recipient_allowed = recipient_allowed
        self.repository = DeliveryRepository(database)
        self.runner = DeliveryRunner(bot, self.repository, self.eligible, clock=clock)

    async def queue(self, connection: aiosqlite.Connection, form: Form, now: datetime) -> str:
        if (
            not self.administrator(form.actor_id)
            or form.recipient is None
            or not self.recipient_allowed(form.recipient.telegram_id)
            or text_problem(form.body)
        ):
            raise DirectMessageUnavailable()
        recipient = form.recipient.telegram_id
        methods = text_methods(recipient, form.body)
        if len(methods) != 1:
            raise DirectMessageUnavailable()
        job = await store.enqueue(
            connection,
            SCOPE,
            form.id,
            recipient,
            [freeze(method, recipient) for method in methods],
            now,
        )
        return job.id

    async def eligible(self, job: Job) -> bool:
        if job.scope != SCOPE or not self.recipient_allowed(job.recipient_id):
            return False
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT actor_id,recipient_id FROM direct_message_forms "
                "WHERE delivery_job=? AND phase='saved' AND id=?",
                (job.id, job.reference),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return (
            row is not None
            and row["recipient_id"] == job.recipient_id
            and self.administrator(row["actor_id"])
        )

    async def advance(self, job_id: str) -> Job:
        current = await self.repository.recover(job_id, now=self.clock())
        if current.scope != SCOPE:
            raise DeliveryUnavailable()
        if not await self.eligible(current):
            async with self.database.transaction() as connection:
                await store.discard_unstarted(connection, job_id, "access_revoked")
            return await self.repository.get(job_id)
        return await self.runner.next(job_id)

    async def tick(self) -> None:
        for job_id in await self.repository.due(SCOPE, now=self.clock(), limit=16):
            await self.advance(job_id)
