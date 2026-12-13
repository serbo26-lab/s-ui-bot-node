"""Delete only recorded bot UI messages, never user input or another live screen."""

from dataclasses import dataclass, field
from datetime import datetime

import aiosqlite
from aiogram.methods import DeleteMessage, EditMessageReplyMarkup
from aiogram.types import InlineKeyboardMarkup

from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.delivery.requests import freeze
from sui_bot.telegram.delivery.scheduling import RUNNABLE, WORK_JOIN
from sui_bot.telegram.support.publication import screen_holds

SCOPE = "support.ui_cleanup"


@dataclass(frozen=True)
class Artifact:
    actor_id: int = field(repr=False)
    message_id: int
    token: str = field(repr=False)
    cleanup_job: str | None = field(repr=False)


async def register(
    connection: aiosqlite.Connection, actor_id: int, message_id: int, token: str
) -> None:
    async with connection.execute(
        "SELECT cleanup_job FROM support_ui_artifacts WHERE actor_id=? AND message_id=?",
        (actor_id, message_id),
    ) as cursor:
        previous = await cursor.fetchone()
    if previous is not None:
        await store.discard_unstarted(connection, previous[0], "ui_target_reused")
    await connection.execute(
        "INSERT INTO support_ui_artifacts(actor_id,message_id,view_token) VALUES(?,?,?) "
        "ON CONFLICT(actor_id,message_id) DO UPDATE SET "
        "view_token=excluded.view_token,cleanup_job=NULL",
        (actor_id, message_id, token),
    )


async def collect(
    connection: aiosqlite.Connection, publication: aiosqlite.Row, *, complete: bool
) -> None:
    async with connection.execute(
        "SELECT result_message_id FROM telegram_delivery_steps "
        "WHERE job_id=? AND phase='done' AND request_name LIKE 'send%'",
        (publication["fallback_job"],),
    ) as cursor:
        known = [row[0] for row in await cursor.fetchall()]
    for identifier in known:
        # Partial fallback collection cannot steal a target already transferred
        # to a successfully displayed newer screen.
        await connection.execute(
            "INSERT INTO support_ui_artifacts(actor_id,message_id,view_token) VALUES(?,?,?) "
            "ON CONFLICT(actor_id,message_id) DO NOTHING",
            (publication["actor_id"], identifier, publication["view_token"]),
        )
    if complete:
        await register(
            connection,
            publication["actor_id"],
            publication["shown_message_id"] or publication["original_message_id"],
            publication["view_token"],
        )


async def release_in(
    connection: aiosqlite.Connection, token: str, *, keep: int | None, now: datetime
) -> None:
    async with connection.execute(
        "SELECT * FROM support_presentations WHERE view_token=?", (token,)
    ) as cursor:
        publication = await cursor.fetchone()
    if publication is None:
        return
    await collect(connection, publication, complete=False)
    async with connection.execute(
        "SELECT * FROM support_ui_artifacts WHERE view_token=?", (token,)
    ) as cursor:
        rows = list(await cursor.fetchall())
    for row in rows:
        if row["message_id"] == keep:
            await store.discard_unstarted(connection, row["cleanup_job"], "ui_target_reused")
            await connection.execute(
                "DELETE FROM support_ui_artifacts WHERE actor_id=? AND message_id=?",
                (row["actor_id"], keep),
            )
            continue
        await schedule(connection, row["actor_id"], row["message_id"], token, now)


async def schedule(
    connection: aiosqlite.Connection, actor_id: int, message_id: int, token: str, now: datetime
) -> None:
    method = DeleteMessage(chat_id=actor_id, message_id=message_id)
    job = await store.enqueue(
        connection,
        SCOPE,
        token + ":" + str(message_id),
        actor_id,
        [freeze(method, actor_id)],
        now,
    )
    await connection.execute(
        "UPDATE support_ui_artifacts SET cleanup_job=? WHERE actor_id=? AND message_id=?",
        (job.id, actor_id, message_id),
    )


class ArtifactRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def closing_target(self, token: str, message_id: int) -> None:
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT * FROM support_presentations WHERE view_token=?", (token,)
            ) as cursor:
                publication = await cursor.fetchone()
            if publication is None or message_id not in {
                publication["original_message_id"],
                publication["shown_message_id"],
            }:
                raise NavigationUnavailable()
            await register(connection, publication["actor_id"], message_id, token)

    async def release(self, token: str, *, keep: int | None, now: datetime) -> None:
        async with self.database.transaction() as connection:
            await release_in(connection, token, keep=keep, now=now)

    async def queue_orphans(self, *, now: datetime) -> None:
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT p.*,n.active_token FROM support_presentations p "
                "LEFT JOIN navigation_messages n ON n.actor_id=p.actor_id AND n.chat_id=p.actor_id "
                "AND n.message_id=p.shown_message_id WHERE p.phase='complete' "
                "AND (n.active_token IS NULL OR n.active_token<>CASE "
                "WHEN p.shown_message_id=p.original_message_id THEN p.view_token "
                "ELSE p.footer_token END) "
                "AND NOT EXISTS(SELECT 1 FROM support_form_ui u "
                "JOIN support_forms f ON f.id=u.form_id WHERE u.prompt_token=n.active_token "
                "AND f.origin_token IN (p.view_token,p.footer_token)) "
                "AND NOT EXISTS(SELECT 1 FROM support_presentations replacement "
                "WHERE n.active_token IN (replacement.view_token,replacement.footer_token) "
                "AND replacement.replaces_token IN (p.view_token,p.footer_token) "
                "AND replacement.phase<>'complete') "
                "AND NOT EXISTS(" + screen_holds.PENDING + ") "
                "AND EXISTS(SELECT 1 FROM support_ui_artifacts a WHERE a.view_token=p.view_token "
                "AND a.cleanup_job IS NULL) LIMIT 32",
            ) as cursor:
                rows = list(await cursor.fetchall())
            for row in rows:
                await release_in(
                    connection,
                    row["view_token"],
                    keep=row["shown_message_id"] if row["active_token"] is not None else None,
                    now=now,
                )

    async def pending(
        self, actor_id: int | None = None, *, now: datetime, limit: int = 32
    ) -> tuple[Artifact, ...]:
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("Invalid UI cleanup batch size")
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT a.* FROM support_ui_artifacts a "
                "JOIN telegram_delivery_jobs j ON j.id=a.cleanup_job "
                "JOIN support_presentations p ON p.view_token=a.view_token "
                + WORK_JOIN
                + " WHERE (:actor IS NULL OR a.actor_id=:actor) "
                "AND (work.phase IS NULL OR work.phase IN ('ready','inflight')) AND "
                + RUNNABLE
                + " AND (work.phase IS NULL OR work.phase='inflight' OR NOT EXISTS("
                + screen_holds.PENDING
                + ")) ORDER BY a.rowid LIMIT :limit",
                {"actor": actor_id, "now": to_timestamp(now), "limit": limit},
            ) as cursor,
        ):
            return tuple(
                Artifact(row["actor_id"], row["message_id"], row["view_token"], row["cleanup_job"])
                for row in await cursor.fetchall()
            )

    async def eligible(self, job: Job) -> bool:
        if job.scope != SCOPE:
            return False
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT a.*,p.footer_token FROM support_ui_artifacts a "
                "JOIN support_presentations p ON p.view_token=a.view_token "
                "WHERE a.cleanup_job=? AND a.actor_id=?",
                (job.id, job.recipient_id),
            ) as cursor:
                artifact = await cursor.fetchone()
            if artifact is None:
                return False
            if await screen_holds.pending(connection, artifact["view_token"]):
                return False
            async with connection.execute(
                "SELECT active_token FROM navigation_messages WHERE actor_id=? AND chat_id=? "
                "AND message_id=?",
                (artifact["actor_id"], artifact["actor_id"], artifact["message_id"]),
            ) as cursor:
                binding = await cursor.fetchone()
            if binding is None or binding[0] in {artifact["view_token"], artifact["footer_token"]}:
                return True
            await store.discard_unstarted(connection, job.id, "ui_target_reused")
            await connection.execute(
                "DELETE FROM support_ui_artifacts WHERE cleanup_job=?", (job.id,)
            )
            return False

    async def confirmed(self, artifact: Artifact, *, now: datetime) -> None:
        if artifact.cleanup_job is None:
            return
        async with self.database.transaction() as connection:
            job = await store.job(connection, artifact.cleanup_job)
            if job.phase == "done":
                await connection.execute(
                    "DELETE FROM support_ui_artifacts WHERE actor_id=? "
                    "AND message_id=? AND cleanup_job=?",
                    (artifact.actor_id, artifact.message_id, artifact.cleanup_job),
                )
            elif job.phase == "failed" and job.outcome_code == "bad_request":
                await self._deactivate_root(connection, artifact, now)

    async def _deactivate_root(
        self, connection: aiosqlite.Connection, artifact: Artifact, now: datetime
    ) -> None:
        async with connection.execute(
            "SELECT 1 FROM support_ui_artifacts a JOIN support_presentations p "
            "ON p.view_token=a.view_token JOIN telegram_delivery_steps s ON s.job_id=a.cleanup_job "
            "WHERE a.actor_id=? AND a.message_id=? AND a.cleanup_job=? "
            "AND a.message_id IN (p.original_message_id,p.shown_message_id) "
            "AND s.phase='failed' AND s.request_name='deleteMessage'",
            (artifact.actor_id, artifact.message_id, artifact.cleanup_job),
        ) as cursor:
            if await cursor.fetchone() is None:
                return
        method = EditMessageReplyMarkup(
            chat_id=artifact.actor_id,
            message_id=artifact.message_id,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[]),
        )
        job = await store.enqueue(
            connection,
            SCOPE,
            artifact.token + ":deactivate:" + str(artifact.message_id),
            artifact.actor_id,
            [freeze(method, artifact.actor_id)],
            now,
        )
        await connection.execute(
            "UPDATE support_ui_artifacts SET cleanup_job=? WHERE actor_id=? AND message_id=? "
            "AND cleanup_job=?",
            (job.id, artifact.actor_id, artifact.message_id, artifact.cleanup_job),
        )
