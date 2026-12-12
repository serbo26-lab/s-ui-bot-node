"""Freeze recipient plans with intent resolution before making Telegram calls."""

from datetime import datetime

import aiosqlite
from aiogram.methods import SendMessage
from aiogram.types import MessageEntity

from sui_bot.content.models import utf16_length
from sui_bot.identifiers import positive
from sui_bot.navigation.models import ViewState
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import from_timestamp, to_timestamp
from sui_bot.telegram.content import document_text
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.requests import freeze
from sui_bot.telegram.delivery.scheduling import RUNNABLE, WORK_JOIN
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.support.notices.models import (
    ADMIN_NOTICE,
    NOTICE,
    SCOPE,
    Intent,
    Notice,
    NoticeUnavailable,
    PreparedNotice,
)

INTENT = (
    "SELECT d.*,t.user_id,m.sender_user_id,m.is_note FROM support_delivery_intents d "
    "JOIN support_tickets t ON t.id=d.ticket_id JOIN support_messages m "
    "ON m.id=d.message_id AND m.ticket_id=d.ticket_id "
)


def intent_from(row: aiosqlite.Row) -> Intent:
    if row["is_note"]:
        raise NoticeUnavailable()
    return Intent(
        row["id"],
        row["ticket_id"],
        row["message_id"],
        row["user_id"],
        row["sender_user_id"],
        row["audience"],
        row["kind"],
        from_timestamp(row["created_at"]),
    )


def notice_from(row: aiosqlite.Row) -> Notice:
    return Notice(
        row["id"],
        row["intent_id"],
        row["ticket_id"],
        row["actor_id"],
        bool(row["requires_admin"]),
        row["view_token"],
        row["phase"],
        row["send_job"],
        row["controls_job"],
        row["cleanup_job"],
        row["message_id"],
    )


def validate_plan(intent: Intent, plan: PreparedNotice) -> None:
    view, screen = plan.view, plan.screen
    positive(view.actor_id)
    administrative = intent.audience == "administrators"
    if (
        view.requires_admin != administrative
        or view.chat_id != view.actor_id
        or view.message_id is not None
        or view.parent_token is not None
        or view.state != screen.state
        or view.state.route != (ADMIN_NOTICE if administrative else NOTICE)
        or view.state.params != {"ticket_id": intent.ticket_id}
        or (administrative and view.actor_id == intent.sender_id)
        or (not administrative and view.actor_id != intent.owner_id)
    ):
        raise NoticeUnavailable()


class NoticeRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def unresolved(self, *, limit: int = 32) -> tuple[Intent, ...]:
        batch_size(limit)
        async with (
            self.database.connect() as connection,
            connection.execute(
                INTENT + "WHERE NOT EXISTS(SELECT 1 FROM support_notice_resolutions r "
                "WHERE r.intent_id=d.id) ORDER BY d.id LIMIT ?",
                (limit,),
            ) as cursor,
        ):
            return tuple(intent_from(row) for row in await cursor.fetchall())

    async def resolve(
        self, intent: Intent, plans: tuple[PreparedNotice, ...], *, now: datetime
    ) -> tuple[Notice, ...]:
        if len({plan.view.actor_id for plan in plans}) != len(plans):
            raise NoticeUnavailable()
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT 1 FROM support_notice_resolutions WHERE intent_id=?", (intent.id,)
            ) as cursor:
                known = await cursor.fetchone()
            if known is None:
                await self._freeze(connection, intent, plans, now)
            async with connection.execute(
                "SELECT * FROM support_notices WHERE intent_id=? ORDER BY id", (intent.id,)
            ) as cursor:
                return tuple(notice_from(row) for row in await cursor.fetchall())

    async def _freeze(
        self,
        connection: aiosqlite.Connection,
        intent: Intent,
        plans: tuple[PreparedNotice, ...],
        now: datetime,
    ) -> None:
        async with connection.execute(INTENT + "WHERE d.id=?", (intent.id,)) as cursor:
            row = await cursor.fetchone()
        if row is None or intent_from(row) != intent:
            raise NoticeUnavailable()
        await connection.execute(
            "INSERT INTO support_notice_resolutions(intent_id,resolved_at) VALUES(?,?)",
            (intent.id, to_timestamp(now)),
        )
        for plan in plans:
            validate_plan(intent, plan)
            await self._enqueue(connection, intent, plan, now)

    async def _enqueue(
        self, connection: aiosqlite.Connection, intent: Intent, plan: PreparedNotice, now: datetime
    ) -> None:
        view = plan.view
        async with connection.execute(
            "SELECT state_json FROM navigation_views WHERE token=? AND actor_id=? "
            "AND chat_id=actor_id AND parent_token IS NULL AND requires_admin=? "
            "AND message_id IS NULL AND closed_at IS NULL AND expires_at>?",
            (view.token, view.actor_id, view.requires_admin, to_timestamp(now)),
        ) as cursor:
            selected = await cursor.fetchone()
            if selected is None or ViewState.model_validate_json(selected[0]) != view.state:
                raise NoticeUnavailable()
        body = document_text(plan.screen.title, plan.screen.body)
        if not 1 <= utf16_length(body.text) <= 4096:
            raise ValueError("A support notification must fit one complete message")
        method = SendMessage(
            chat_id=view.actor_id,
            text=body.text,
            parse_mode=None,
            entities=[MessageEntity.model_validate(entity.to_dict()) for entity in body.entities],
        )
        job = await store.enqueue(
            connection,
            SCOPE,
            f"{intent.id}:{view.actor_id}",
            view.actor_id,
            [freeze(method, view.actor_id)],
            now,
        )
        await connection.execute(
            "INSERT INTO support_notices(intent_id,ticket_id,actor_id,requires_admin,view_token,"
            "send_job,created_at,markup_json) VALUES(?,?,?,?,?,?,?,?)",
            (
                intent.id,
                intent.ticket_id,
                view.actor_id,
                view.requires_admin,
                view.token,
                job.id,
                to_timestamp(now),
                ScreenPublisher.markup(plan.screen, view.token).model_dump_json(),
            ),
        )

    async def get(self, identifier: int) -> Notice:
        positive(identifier)
        async with (
            self.database.connect() as connection,
            connection.execute("SELECT * FROM support_notices WHERE id=?", (identifier,)) as cursor,
        ):
            row = await cursor.fetchone()
        if row is None:
            raise NoticeUnavailable()
        return notice_from(row)

    async def by_job(self, job_id: str) -> Notice:
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT * FROM support_notices WHERE send_job=? OR controls_job=? OR cleanup_job=?",
                (job_id, job_id, job_id),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        if row is None:
            raise NoticeUnavailable()
        return notice_from(row)

    async def by_token(self, token: str) -> Notice:
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT * FROM support_notices WHERE view_token=?", (token,)
            ) as cursor,
        ):
            row = await cursor.fetchone()
        if row is None:
            raise NoticeUnavailable()
        return notice_from(row)

    async def dismiss(self, row: Notice) -> None:
        async with self.database.transaction() as connection:
            await connection.execute(
                "UPDATE support_notices SET phase='stopped' WHERE id=? AND actor_id=? "
                "AND message_id=? AND publication_token IS NULL "
                "AND phase IN ('controls','current','failed')",
                (row.id, row.actor_id, row.message_id),
            )

    async def pending(self, *, now: datetime, limit: int = 32) -> tuple[Notice, ...]:
        batch_size(limit)
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT n.* FROM support_notices n JOIN telegram_delivery_jobs j "
                "ON j.id=CASE n.phase WHEN 'queued' THEN n.send_job "
                "WHEN 'controls' THEN n.controls_job END "
                + WORK_JOIN
                + "WHERE n.phase IN ('queued','controls') AND "
                + RUNNABLE
                + " ORDER BY n.id LIMIT :limit",
                {"now": to_timestamp(now), "limit": limit},
            ) as cursor,
        ):
            return tuple(notice_from(row) for row in await cursor.fetchall())


def batch_size(limit: int) -> None:
    if type(limit) is not int or not 1 <= limit <= 128:
        raise ValueError("Invalid support notification batch size")
