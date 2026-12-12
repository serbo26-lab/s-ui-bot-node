"""Public receipts API; plans contain frozen requests rather than mutable SDK objects."""

from datetime import datetime
from typing import Any

from aiogram.methods.base import TelegramMethod

from sui_bot.identifiers import positive
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import Claim, Job, KnownResult, Phase
from sui_bot.telegram.delivery.requests import freeze


class DeliveryRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def enqueue(
        self,
        scope: str,
        reference: str,
        recipient_id: int,
        methods: list[TelegramMethod[Any]],
        *,
        now: datetime,
    ) -> Job:
        positive(recipient_id)
        requests = [freeze(method, recipient_id) for method in methods]
        async with self.database.transaction() as connection:
            return await store.enqueue(connection, scope, reference, recipient_id, requests, now)

    async def get(self, job_id: str) -> Job:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            return await store.job(connection, job_id)

    async def claim(self, job_id: str, *, now: datetime) -> Claim | None:
        async with self.database.transaction() as connection:
            return await store.claim(connection, job_id, now)

    async def recover(self, job_id: str, *, now: datetime) -> Job:
        async with self.database.transaction() as connection:
            return await store.recover(connection, job_id, now)

    async def finish(
        self,
        claim: Claim,
        phase: Phase,
        code: str,
        *,
        message_id: int | None = None,
        not_before: datetime,
    ) -> None:
        if phase not in {"ready", "done", "failed", "ambiguous"}:
            raise ValueError("Invalid delivery completion phase")
        if phase == "done":
            if message_id is None:
                raise ValueError("A confirmed delivery requires its result message")
            positive(message_id)
        elif message_id is not None:
            raise ValueError("Only a confirmed delivery has a result message")
        async with self.database.transaction() as connection:
            await store.finish(
                connection, claim, phase, code, message_id=message_id, not_before=not_before
            )

    async def known(self, job_id: str) -> tuple[KnownResult, ...]:
        async with self.database.connect() as connection:
            await store.job(connection, job_id)
            async with connection.execute(
                "SELECT ordinal,request_name,result_message_id FROM telegram_delivery_steps "
                "WHERE job_id=? AND phase='done' ORDER BY ordinal",
                (job_id,),
            ) as cursor:
                return tuple(KnownResult(*row) for row in await cursor.fetchall())

    async def due(self, scope: str, *, now: datetime, limit: int = 32) -> tuple[str, ...]:
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("Invalid delivery batch size")
        timestamp = to_timestamp(now)
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT j.id FROM telegram_delivery_jobs j JOIN telegram_delivery_steps s "
                "ON s.job_id=j.id WHERE j.scope=? AND s.phase IN ('ready','inflight') "
                "AND s.not_before<=? AND (s.phase='ready' OR s.lease_until<=?) "
                "AND NOT EXISTS(SELECT 1 FROM telegram_delivery_steps p "
                "WHERE p.job_id=j.id AND p.ordinal<s.ordinal AND p.phase<>'done') "
                "ORDER BY j.created_at,j.id LIMIT ?",
                (scope, timestamp, timestamp, limit),
            ) as cursor,
        ):
            return tuple(row[0] for row in await cursor.fetchall())
