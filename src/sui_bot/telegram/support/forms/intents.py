"""Link saved input to one history plan in the publication transaction."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

import aiosqlite

from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.repository import bind_context, retire_context
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.delivery.scheduling import PUBLICATION_JOB, RUNNABLE, WORK_JOIN
from sui_bot.telegram.support.forms.binding import source_token
from sui_bot.telegram.support.history import HistoryScreen
from sui_bot.telegram.support.publication import artifacts

StopCode = Literal["access_revoked", "origin_unavailable", "ticket_unavailable"]


async def existing(
    connection: aiosqlite.Connection, form_id: str, view: View, frame: HistoryScreen
) -> str | None:
    async with connection.execute(
        "SELECT f.*,i.publication_token,i.stopped_code FROM support_forms f "
        "JOIN support_presentation_intents i ON i.form_id=f.id WHERE f.id=?",
        (form_id,),
    ) as cursor:
        form = await cursor.fetchone()
    if (
        form is None
        or form["phase"] != "saved"
        or form["actor_id"] != view.actor_id
        or bool(form["requires_admin"]) != view.requires_admin
        or form["ticket_id"] != frame.controls.state.params.get("ticket_id")
        or form["stopped_code"] is not None
    ):
        raise NavigationUnavailable()
    if not any(
        item.source.id == form["result_message_id"] and item.accessible for item in frame.entries
    ):
        raise NavigationUnavailable()
    token = form["publication_token"]
    return None if token is None else str(token)


async def link(
    connection: aiosqlite.Connection, form_id: str, view: View, message_id: int, now: datetime
) -> None:
    cursor = await connection.execute(
        "UPDATE support_presentation_intents SET publication_token=? "
        "WHERE form_id=? AND publication_token IS NULL AND stopped_code IS NULL",
        (view.token, form_id),
    )
    if cursor.rowcount != 1:
        raise NavigationUnavailable()
    async with connection.execute(
        "SELECT origin_token FROM support_forms WHERE id=?", (form_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise NavigationUnavailable()
    origin = str(row[0])
    expected = await source_token(connection, form_id, view.actor_id, origin, message_id)
    await bind_context(
        connection,
        view.token,
        view.actor_id,
        view.actor_id,
        message_id,
        now,
        view.requires_admin,
        expected_token=expected,
    )


async def complete(connection: aiosqlite.Connection, token: str, now: datetime) -> None:
    await connection.execute(
        "UPDATE support_presentation_intents SET completed_at=COALESCE(completed_at,?) "
        "WHERE publication_token=?",
        (to_timestamp(now), token),
    )
    async with connection.execute(
        "SELECT f.actor_id,v.message_id,v.token FROM support_presentation_intents i "
        "JOIN support_forms f ON f.id=i.form_id JOIN support_form_ui u ON u.form_id=f.id "
        "JOIN navigation_views v ON v.token=u.prompt_token "
        "JOIN navigation_messages n ON n.active_token=v.token "
        "WHERE i.publication_token=? AND v.closed_at IS NULL",
        (token,),
    ) as cursor:
        prompts = list(await cursor.fetchall())
    for prompt in prompts:
        await retire_context(connection, prompt["token"], now)
        await artifacts.register(connection, prompt["actor_id"], prompt["message_id"], token)
        await artifacts.schedule(connection, prompt["actor_id"], prompt["message_id"], token, now)


@dataclass(frozen=True)
class SenderIntent:
    form_id: str = field(repr=False)
    actor_id: int = field(repr=False)
    requires_admin: bool
    ticket_id: int
    message_id: int
    origin_token: str = field(repr=False)
    submitted_message_id: int
    publication_token: str | None = field(repr=False)


def from_row(row: aiosqlite.Row) -> SenderIntent:
    return SenderIntent(
        row["id"],
        row["actor_id"],
        bool(row["requires_admin"]),
        row["ticket_id"],
        row["result_message_id"],
        row["origin_token"],
        row["submitted_message_id"],
        row["publication_token"],
    )


class SenderIntents:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def get(self, form_id: str, actor_id: int) -> SenderIntent:
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT f.*,i.publication_token FROM support_forms f "
                "JOIN support_presentation_intents i ON i.form_id=f.id "
                "WHERE f.id=? AND f.actor_id=? AND f.phase='saved'",
                (form_id, actor_id),
            ) as cursor,
        ):
            row = await cursor.fetchone()
            if row is None:
                raise NavigationUnavailable()
            return from_row(row)

    async def pending(self, *, now: datetime, limit: int = 32) -> tuple[SenderIntent, ...]:
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("Invalid sender-presentation batch size")
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT f.*,i.publication_token FROM support_presentation_intents i "
                "JOIN support_forms f ON f.id=i.form_id "
                "LEFT JOIN support_presentations p ON p.view_token=i.publication_token "
                + PUBLICATION_JOB
                + WORK_JOIN
                + "WHERE f.phase='saved' AND i.completed_at IS NULL AND i.stopped_code IS NULL "
                "AND (i.publication_token IS NULL OR p.phase IN ('primary','fallback','controls')) "
                "AND " + RUNNABLE + " ORDER BY i.created_at,f.id LIMIT :limit",
                {"now": to_timestamp(now), "limit": limit},
            ) as cursor,
        ):
            return tuple(from_row(row) for row in await cursor.fetchall())

    async def stop(self, form_id: str, code: StopCode) -> None:
        if code not in {"access_revoked", "origin_unavailable", "ticket_unavailable"}:
            raise ValueError("Invalid sender-presentation stop code")
        async with self.database.transaction() as connection:
            await connection.execute(
                "UPDATE support_presentation_intents SET stopped_code=? "
                "WHERE form_id=? AND publication_token IS NULL AND completed_at IS NULL",
                (code, form_id),
            )
