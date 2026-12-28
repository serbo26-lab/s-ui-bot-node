"""Atomic keyboard intent and shared frozen plan; transport happens after commit."""

from datetime import datetime

from aiogram.methods import SendMessage

from sui_bot.identifiers import positive
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import DeliveryUnavailable, Job
from sui_bot.telegram.delivery.scheduling import RUNNABLE, WORK_JOIN
from sui_bot.telegram.menu.receipts import plans
from sui_bot.telegram.menu.receipts.decisions import reuse
from sui_bot.telegram.menu.receipts.models import Keyboard, Reason, fingerprint


class MenuReceipts:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def prepare(
        self,
        actor_id: int,
        keyboard: Keyboard,
        methods: list[SendMessage],
        *,
        reason: Reason,
        now: datetime,
        update_id: int | None = None,
    ) -> Job | None:
        selected = Reason(reason)
        desired = fingerprint(keyboard)
        frozen = plans.requests(actor_id, keyboard, methods)
        reference = plans.reference(selected, actor_id, update_id)
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT telegram_id FROM customers WHERE telegram_id=?", (actor_id,)
            ) as cursor:
                if await cursor.fetchone() is None:
                    raise DeliveryUnavailable()
            async with connection.execute(
                "SELECT fingerprint,job_id,last_update_id FROM menu_keyboard_receipts "
                "WHERE telegram_id=?",
                (actor_id,),
            ) as cursor:
                current = await cursor.fetchone()
            async with connection.execute(
                "SELECT id FROM telegram_delivery_jobs WHERE scope=? AND reference=?",
                (plans.SCOPE, reference),
            ) as cursor:
                original = await cursor.fetchone()
            if original is not None:
                if current is None or original[0] != current["job_id"]:
                    return None
                return await store.enqueue(
                    connection, plans.SCOPE, reference, actor_id, frozen, now
                )
            if current is not None:
                previous = current["last_update_id"]
                if update_id is not None and previous is not None and update_id <= previous:
                    return None
                pending = await store.recover(connection, current["job_id"], now)
                if reuse(pending, unchanged=current["fingerprint"] == desired, reason=selected):
                    if update_id is not None:
                        await connection.execute(
                            "UPDATE menu_keyboard_receipts SET last_update_id=? "
                            "WHERE telegram_id=?",
                            (update_id, actor_id),
                        )
                    return pending
            job = await store.enqueue(connection, plans.SCOPE, reference, actor_id, frozen, now)
            await connection.execute(
                "INSERT INTO menu_keyboard_receipts"
                "(telegram_id,fingerprint,job_id,last_update_id) VALUES(?,?,?,?) "
                "ON CONFLICT(telegram_id) DO UPDATE SET "
                "fingerprint=excluded.fingerprint,job_id=excluded.job_id,"
                "last_update_id=COALESCE(excluded.last_update_id,"
                "menu_keyboard_receipts.last_update_id)",
                (actor_id, desired, job.id, update_id),
            )
            return job

    async def current(self, job: Job, desired: str) -> bool:
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT 1 FROM menu_keyboard_receipts WHERE telegram_id=? "
                "AND job_id=? AND fingerprint=?",
                (job.recipient_id, job.id, desired),
            ) as cursor,
        ):
            return await cursor.fetchone() is not None

    async def recipients(self, *, after: int = 0, limit: int = 32) -> tuple[tuple[int, str], ...]:
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("Invalid menu refresh directory page")
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT telegram_id,fingerprint FROM menu_keyboard_receipts "
                "WHERE telegram_id>? ORDER BY telegram_id "
                "LIMIT ?",
                (after, limit),
            ) as cursor,
        ):
            return tuple((row[0], row[1]) for row in await cursor.fetchall())

    async def pending(self, actor_id: int) -> Job | None:
        positive(actor_id)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            async with connection.execute(
                "SELECT job_id FROM menu_keyboard_receipts WHERE telegram_id=?", (actor_id,)
            ) as cursor:
                row = await cursor.fetchone()
            return await store.job(connection, row[0]) if row is not None else None

    async def due(self, *, now: datetime, limit: int = 16) -> tuple[str, ...]:
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("Invalid menu retry batch size")
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT j.id FROM menu_keyboard_receipts receipt "
                "JOIN telegram_delivery_jobs j ON j.id=receipt.job_id "
                + WORK_JOIN
                + " WHERE work.phase IN ('ready','inflight') AND "
                + RUNNABLE
                + " ORDER BY j.created_at,j.id LIMIT :limit",
                {"now": to_timestamp(now), "limit": limit},
            ) as cursor,
        ):
            return tuple(row[0] for row in await cursor.fetchall())
