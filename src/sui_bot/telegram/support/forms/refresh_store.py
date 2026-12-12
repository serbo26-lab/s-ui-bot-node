"""Persist one fixed-body refresh while retaining the current inline form generation."""

from dataclasses import dataclass, field
from datetime import datetime

import aiosqlite
from aiogram.methods import EditMessageReplyMarkup, EditMessageText

from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.delivery.requests import freeze, thaw
from sui_bot.telegram.support.history import HistoryScreen
from sui_bot.telegram.support.params import HistoryParams
from sui_bot.telegram.support.publication.refresh_checks import UNCHECKED

SCOPE = "support.inline_refresh"
TARGET = (
    "SELECT f.id,f.actor_id,f.requires_admin,f.ticket_id,u.prompt_token,v.message_id,"
    "o.state_json,t.revision,s.request_name,s.request_json "
    "FROM support_form_ui u JOIN support_forms f ON f.id=u.form_id "
    "JOIN navigation_views v ON v.token=u.prompt_token "
    "JOIN navigation_messages n ON n.active_token=v.token "
    "JOIN navigation_views o ON o.token=f.origin_token "
    "JOIN support_presentations p ON p.view_token=o.token "
    "JOIN support_tickets t ON t.id=f.ticket_id "
    "JOIN telegram_delivery_jobs j ON j.scope='support.form_controls' AND j.reference=v.token "
    "JOIN telegram_delivery_steps s ON s.job_id=j.id AND s.ordinal=0 "
    "WHERE f.phase='message' AND f.expires_at>:now AND v.closed_at IS NULL "
    "AND v.expires_at>:now AND o.closed_at IS NULL AND o.expires_at>:now "
    "AND p.phase='complete' AND p.primary_job IS NOT NULL "
    "AND p.shown_message_id=p.original_message_id AND v.message_id=o.message_id "
    "AND v.actor_id=f.actor_id AND v.requires_admin=f.requires_admin "
    "AND p.actor_id=f.actor_id AND p.ticket_id=f.ticket_id "
    "AND p.requires_admin=f.requires_admin AND v.parent_token=o.token "
    "AND json_extract(o.state_json,'$.params.presentation')='native' "
    "AND json_extract(v.state_json,'$.params.inline')=1 "
    "AND json_extract(v.state_json,'$.params.form_id')=f.id AND s.phase='done' "
)


@dataclass(frozen=True)
class InlineTarget:
    form_id: str = field(repr=False)
    actor_id: int = field(repr=False)
    requires_admin: bool
    ticket_id: int
    token: str = field(repr=False)
    message_id: int
    params: HistoryParams
    revision: int


def from_row(row: aiosqlite.Row) -> InlineTarget:
    return InlineTarget(
        row["id"],
        row["actor_id"],
        bool(row["requires_admin"]),
        row["ticket_id"],
        row["prompt_token"],
        row["message_id"],
        HistoryParams.model_validate(ViewState.model_validate_json(row["state_json"]).params),
        row["revision"],
    )


class InlineRefreshStore:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def changed(self, *, now: datetime) -> tuple[InlineTarget, ...]:
        async with (
            self.database.connect() as connection,
            connection.execute(
                TARGET + UNCHECKED + "AND (t.revision>COALESCE((SELECT r.revision "
                "FROM support_inline_refreshes r WHERE r.form_id=f.id),"
                "json_extract(o.state_json,'$.params.revision')) OR EXISTS("
                "SELECT 1 FROM support_inline_refreshes r JOIN telegram_delivery_steps old "
                "ON old.job_id=r.job_id WHERE r.form_id=f.id AND r.context_token<>v.token "
                "AND old.phase IN ('failed','ambiguous'))) "
                "AND NOT EXISTS(SELECT 1 FROM support_inline_refreshes r "
                "JOIN telegram_delivery_steps pending ON pending.job_id=r.job_id "
                "WHERE r.form_id=f.id AND pending.phase IN ('ready','inflight')) "
                "ORDER BY f.rowid LIMIT 32",
                {"now": to_timestamp(now)},
            ) as cursor,
        ):
            return tuple(from_row(row) for row in await cursor.fetchall())

    async def enqueue(
        self, target: InlineTarget, frame: HistoryScreen, *, now: datetime
    ) -> Job | None:
        native = frame.native()
        if native is None:
            return None
        params = HistoryParams.model_validate(frame.controls.state.params)
        async with self.database.transaction() as connection:
            async with connection.execute(
                TARGET + "AND f.id=:form AND u.prompt_token=:token",
                {"now": to_timestamp(now), "form": target.form_id, "token": target.token},
            ) as cursor:
                selected = await cursor.fetchone()
            if selected is None or selected["revision"] != params.revision:
                raise NavigationUnavailable()
            if from_row(selected) != target or target.ticket_id != params.ticket_id:
                raise NavigationUnavailable()
            async with connection.execute(
                "SELECT * FROM support_inline_refreshes WHERE form_id=?", (target.form_id,)
            ) as cursor:
                previous = await cursor.fetchone()
            if previous is not None:
                pending = await store.recover(connection, previous["job_id"], now)
                if pending.phase in {"ready", "inflight"}:
                    return None
                if previous["revision"] >= params.revision and (
                    previous["context_token"] == target.token or pending.phase == "done"
                ):
                    return None
            controls = thaw(selected["request_name"], selected["request_json"], target.actor_id)
            if not isinstance(controls, EditMessageReplyMarkup):
                raise NavigationUnavailable()
            method = EditMessageText(
                chat_id=target.actor_id,
                message_id=target.message_id,
                rich_message=native,
                reply_markup=controls.reply_markup,
            )
            job = await store.enqueue(
                connection,
                SCOPE,
                f"{target.form_id}:{params.revision}:{target.token}",
                target.actor_id,
                [freeze(method, target.actor_id)],
                now,
            )
            await connection.execute(
                "INSERT INTO support_inline_refreshes(form_id,context_token,revision,job_id) "
                "VALUES(?,?,?,?) ON CONFLICT(form_id) DO UPDATE SET "
                "context_token=excluded.context_token,revision=excluded.revision,job_id=excluded.job_id",
                (target.form_id, target.token, params.revision, job.id),
            )
            return job

    async def current(self, job: Job, *, now: datetime) -> InlineTarget | None:
        async with (
            self.database.connect() as connection,
            connection.execute(
                TARGET + "AND EXISTS(SELECT 1 FROM support_inline_refreshes r "
                "WHERE r.form_id=f.id AND r.context_token=v.token AND r.job_id=:job)",
                {"now": to_timestamp(now), "job": job.id},
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return None if row is None else from_row(row)
