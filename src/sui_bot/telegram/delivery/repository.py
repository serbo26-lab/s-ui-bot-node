"""Public receipts API; plans contain frozen requests rather than mutable SDK objects."""

from datetime import datetime
from typing import Any

from aiogram.methods.base import TelegramMethod

from sui_bot.identifiers import positive
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import Claim, Job, KnownResult, Phase
from sui_bot.telegram.delivery.requests import FIXED_TARGET, freeze
from sui_bot.telegram.delivery.scheduling import RUNNABLE, WORK_JOIN
from sui_bot.users.availability import record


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
            if claim.request_name not in FIXED_TARGET and (
                (phase == "done" and code == "confirmed")
                or (phase == "failed" and code == "recipient_unreachable")
            ):
                await record(
                    connection, claim.recipient_id, reachable=phase == "done", at=not_before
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

    async def release_before_send(self, claim: Claim, *, revoked: bool, now: datetime) -> None:
        async with self.database.transaction() as connection:
            await store.release_before_send(
                connection,
                claim,
                "access_revoked" if revoked else "access_check_error",
                revoked=revoked,
                now=now,
            )

    async def authorize_send(self, claim: Claim, *, now: datetime) -> bool:
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT lease_until FROM telegram_delivery_steps "
                "WHERE job_id=? AND ordinal=? AND phase='inflight' AND lease=? AND attempts=?",
                (claim.job_id, claim.ordinal, claim.lease, claim.attempt),
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                return False
            if row[0] > to_timestamp(now):
                return True
            await store.release_before_send(
                connection, claim, "access_check_error", revoked=False, now=now
            )
            return False

    async def due(self, scope: str, *, now: datetime, limit: int = 32) -> tuple[str, ...]:
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("Invalid delivery batch size")
        timestamp = to_timestamp(now)
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT j.id FROM telegram_delivery_jobs j "
                + WORK_JOIN
                + " WHERE j.scope=:scope AND work.phase IN ('ready','inflight') AND "
                + RUNNABLE
                + " ORDER BY j.created_at,j.id LIMIT :limit",
                {"scope": scope, "now": timestamp, "limit": limit},
            ) as cursor,
        ):
            return tuple(row[0] for row in await cursor.fetchall())
