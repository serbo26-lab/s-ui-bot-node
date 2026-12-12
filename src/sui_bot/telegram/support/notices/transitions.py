"""Known Telegram receipts authorize controls, current notices and old-UI cleanup."""

from datetime import datetime
from typing import Any

import aiosqlite
from aiogram.methods import DeleteMessage, EditMessageReplyMarkup
from aiogram.methods.base import TelegramMethod
from aiogram.types import InlineKeyboardMarkup

from sui_bot.navigation.repository import bind_context, retire_context
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.requests import freeze
from sui_bot.telegram.support.notices.models import CLEANUP, SCOPE, Notice, NoticeUnavailable
from sui_bot.telegram.support.notices.repository import notice_from

EMPTY_MARKUP = InlineKeyboardMarkup(inline_keyboard=[])


async def find(connection: aiosqlite.Connection, identifier: int) -> aiosqlite.Row:
    async with connection.execute(
        "SELECT * FROM support_notices WHERE id=?", (identifier,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise NoticeUnavailable()
    return row


async def binding(connection: aiosqlite.Connection, row: aiosqlite.Row) -> str | None:
    async with connection.execute(
        "SELECT active_token FROM navigation_messages WHERE actor_id=? AND chat_id=? "
        "AND message_id=?",
        (row["actor_id"], row["actor_id"], row["message_id"]),
    ) as cursor:
        current = await cursor.fetchone()
    return str(current[0]) if current is not None else None


async def retire_known(connection: aiosqlite.Connection, row: aiosqlite.Row, now: datetime) -> None:
    current = await binding(connection, row)
    if current is not None and current != row["view_token"]:
        await connection.execute(
            "UPDATE support_notices SET phase='opened' WHERE id=?", (row["id"],)
        )
        return
    if current is not None:
        await retire_context(connection, row["view_token"], now)
    actor = row["actor_id"]
    methods: list[TelegramMethod[Any]] = [
        EditMessageReplyMarkup(
            chat_id=actor, message_id=row["message_id"], reply_markup=EMPTY_MARKUP
        ),
        DeleteMessage(chat_id=actor, message_id=row["message_id"]),
    ]
    job = await store.enqueue(
        connection,
        CLEANUP,
        str(row["id"]),
        actor,
        [freeze(method, actor) for method in methods],
        now,
    )
    await store.discard_unstarted(connection, row["controls_job"], "notice_superseded")
    await connection.execute(
        "UPDATE support_notices SET phase='superseded',cleanup_job=? WHERE id=?",
        (job.id, row["id"]),
    )


class NoticeTransitions:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def controls(self, identifier: int, *, now: datetime) -> Notice:
        async with self.database.transaction() as connection:
            row = await find(connection, identifier)
            if row["phase"] != "queued":
                return notice_from(row)
            if (await store.job(connection, row["send_job"])).phase != "done":
                raise NoticeUnavailable()
            async with connection.execute(
                "SELECT result_message_id FROM telegram_delivery_steps "
                "WHERE job_id=? AND ordinal=0 AND phase='done'",
                (row["send_job"],),
            ) as cursor:
                known = await cursor.fetchone()
            if known is None or known[0] is None:
                raise NoticeUnavailable()
            message_id = int(known[0])
            await bind_context(
                connection,
                row["view_token"],
                row["actor_id"],
                row["actor_id"],
                message_id,
                now,
                bool(row["requires_admin"]),
            )
            method = EditMessageReplyMarkup(
                chat_id=row["actor_id"],
                message_id=message_id,
                reply_markup=InlineKeyboardMarkup.model_validate_json(row["markup_json"]),
            )
            job = await store.enqueue(
                connection,
                SCOPE,
                str(identifier) + ":controls",
                row["actor_id"],
                [freeze(method, row["actor_id"])],
                now,
            )
            await connection.execute(
                "UPDATE support_notices SET phase='controls',message_id=?,controls_job=? "
                "WHERE id=?",
                (message_id, job.id, identifier),
            )
            return notice_from(await find(connection, identifier))

    async def activate(self, identifier: int, *, now: datetime) -> Notice:
        async with self.database.transaction() as connection:
            row = await find(connection, identifier)
            if row["phase"] != "controls":
                return notice_from(row)
            if (await store.job(connection, row["controls_job"])).phase != "done" or await binding(
                connection, row
            ) != row["view_token"]:
                raise NoticeUnavailable()
            async with connection.execute(
                "SELECT * FROM support_notices WHERE ticket_id=? AND actor_id=? "
                "AND phase='current' AND intent_id>?",
                (row["ticket_id"], row["actor_id"], row["intent_id"]),
            ) as cursor:
                newer = await cursor.fetchone()
            if newer is not None:
                await retire_known(connection, row, now)
            else:
                await self._replace(connection, row, now)
            return notice_from(await find(connection, identifier))

    async def _replace(
        self, connection: aiosqlite.Connection, row: aiosqlite.Row, now: datetime
    ) -> None:
        async with connection.execute(
            "SELECT * FROM support_notices WHERE ticket_id=? AND actor_id=? AND intent_id<? "
            "AND message_id IS NOT NULL AND phase IN ('current','controls','failed') ORDER BY id",
            (row["ticket_id"], row["actor_id"], row["intent_id"]),
        ) as cursor:
            previous = await cursor.fetchall()
        for old in previous:
            await retire_known(connection, old, now)
        await connection.execute(
            "UPDATE support_notices SET phase='current',completed_at=? WHERE id=?",
            (to_timestamp(now), row["id"]),
        )

    async def terminal(self, identifier: int, *, now: datetime, denied: bool = False) -> Notice:
        async with self.database.transaction() as connection:
            row = await find(connection, identifier)
            if row["phase"] not in {"queued", "controls"}:
                return notice_from(row)
            job_id = row["send_job"] if row["phase"] == "queued" else row["controls_job"]
            job = await store.recover(connection, job_id, now)
            if job.phase == "inflight":
                return notice_from(row)
            phase = job.phase if job.phase in {"failed", "ambiguous"} else "stopped"
            if phase == "stopped" and not denied:
                raise NoticeUnavailable()
            await store.discard_unstarted(connection, job_id, "notice_unavailable")
            await connection.execute(
                "UPDATE support_notices SET phase=? WHERE id=?", (phase, identifier)
            )
            return notice_from(await find(connection, identifier))
