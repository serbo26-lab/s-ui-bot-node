"""Publication, request plans and exact display receipts use local atomic commits."""

import json
from datetime import datetime
from typing import Any

import aiosqlite
from aiogram.methods import DeleteMessage, EditMessageReplyMarkup, EditMessageText, SendMessage
from aiogram.methods.base import TelegramMethod
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, MessageEntity

from sui_bot.content.models import RichText
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.repository import retire_context
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support import display
from sui_bot.support.models import Actor, Displayed
from sui_bot.support.queries import ticket
from sui_bot.telegram import screen_receipts
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.delivery.requests import freeze
from sui_bot.telegram.delivery.scheduling import PUBLICATION_JOB, RUNNABLE, WORK_JOIN
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.support.cleanup import proofs as original_cleanup
from sui_bot.telegram.support.forms import intents as sender_intents
from sui_bot.telegram.support.history import HistoryScreen
from sui_bot.telegram.support.notices import source as notice_source
from sui_bot.telegram.support.params import HistoryParams
from sui_bot.telegram.support.publication import artifacts
from sui_bot.telegram.support.publication.models import Publication, PublicationPhase
from sui_bot.telegram.support.publication.replacement import deactivate_replaced
from sui_bot.telegram.support.publication.source import PublicationSource

SCOPE = "support.presentation"
EMPTY_MARKUP = InlineKeyboardMarkup(inline_keyboard=[])


def from_row(row: aiosqlite.Row) -> Publication:
    return Publication(
        row["view_token"],
        row["footer_token"],
        row["actor_id"],
        row["ticket_id"],
        row["original_message_id"],
        bool(row["requires_admin"]),
        row["phase"],
        row["primary_job"],
        row["fallback_job"],
        row["controls_job"],
        row["cleanup_job"],
        row["shown_message_id"],
        row["replaces_token"],
        row["refresh_source_token"] is not None,
    )


async def find(connection: aiosqlite.Connection, token: str) -> aiosqlite.Row:
    async with connection.execute(
        "SELECT * FROM support_presentations WHERE view_token=?", (token,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise NavigationUnavailable()
    return row


async def queue(
    connection: aiosqlite.Connection,
    view: View,
    suffix: str,
    methods: list[TelegramMethod[Any]],
    now: datetime,
) -> Job:
    return await store.enqueue(
        connection,
        SCOPE,
        view.token + ":" + suffix,
        view.actor_id,
        [freeze(method, view.actor_id) for method in methods],
        now,
    )


class PresentationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def get(self, token: str) -> Publication:
        async with self.database.connect() as connection:
            return from_row(await find(connection, token))

    async def by_view(self, token: str) -> Publication | None:
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT * FROM support_presentations WHERE view_token=? OR footer_token=?",
                (token, token),
            ) as cursor,
        ):
            row = await cursor.fetchone()
            return from_row(row) if row is not None else None

    async def pending(self, *, now: datetime, limit: int = 32) -> tuple[Publication, ...]:
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("Invalid support publication batch size")
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT p.* FROM support_presentations p "
                + PUBLICATION_JOB
                + WORK_JOIN
                + " WHERE (p.phase IN ('primary','fallback','controls') OR "
                "(p.phase='complete' AND work.phase IN ('ready','inflight'))) AND "
                + RUNNABLE
                + " ORDER BY p.rowid LIMIT :limit",
                {"now": to_timestamp(now), "limit": limit},
            ) as cursor,
        ):
            return tuple(from_row(row) for row in await cursor.fetchall())

    async def cleanup_permitted(self, publication: Publication) -> bool:
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT active_token FROM navigation_messages "
                "WHERE actor_id=? AND chat_id=? AND message_id=?",
                (publication.actor_id, publication.actor_id, publication.original_message_id),
            ) as cursor,
        ):
            current = await cursor.fetchone()
            return current is None or current[0] == publication.token

    async def skip_cleanup(self, token: str) -> None:
        async with self.database.transaction() as connection:
            row = await find(connection, token)
            await store.discard_unstarted(connection, row["cleanup_job"], "ui_target_reused")

    async def begin(
        self,
        view: View,
        footer: View,
        frame: HistoryScreen,
        message_id: int,
        footer_text: str,
        *,
        now: datetime,
        loading: RichText | None = None,
        cancel_label: str | None = None,
        replaces_token: str | None = None,
        source: PublicationSource | None = None,
        mark_seen: bool = True,
    ) -> Publication:
        if type(mark_seen) is not bool:
            raise ValueError("An explicit display receipt choice is required")
        params = frame_params(view, footer, frame)
        native = frame.native() if params.presentation == "native" else None
        primary = None
        async with self.database.transaction() as connection:
            await source_contexts(connection, view, footer, now)
            if source is not None:
                known = await source.existing(connection, view, frame, message_id, now)
                if known is not None:
                    return from_row(await find(connection, known))
            await replacement_owner(connection, replaces_token, view.actor_id)
            await ticket(
                connection,
                Actor(view.actor_id, view.requires_admin),
                params.ticket_id,
            )
            if native is not None:
                primary = await queue(
                    connection,
                    view,
                    "primary",
                    [
                        EditMessageText(
                            chat_id=view.actor_id,
                            message_id=message_id,
                            rich_message=native,
                            reply_markup=EMPTY_MARKUP,
                        ),
                        EditMessageReplyMarkup(
                            chat_id=view.actor_id,
                            message_id=message_id,
                            reply_markup=ScreenPublisher.markup(frame.controls, view.token),
                        ),
                    ],
                    now,
                )
            fallback = await queue(
                connection,
                view,
                "fallback",
                [
                    EditMessageText(
                        chat_id=view.actor_id,
                        message_id=message_id,
                        text=loading.text if loading is not None else footer_text,
                        entities=[
                            MessageEntity.model_validate(entity.to_dict())
                            for entity in loading.entities
                        ]
                        if loading is not None
                        else [],
                        parse_mode=None,
                        reply_markup=InlineKeyboardMarkup(
                            inline_keyboard=[
                                [
                                    InlineKeyboardButton(
                                        text=cancel_label or frame.controls.buttons[-1][0].label,
                                        callback_data=callback_data(view.token, "close"),
                                    )
                                ]
                            ]
                        ),
                    ),
                    *frame.ordinary(view.actor_id),
                    SendMessage(chat_id=view.actor_id, text=footer_text, parse_mode=None),
                ],
                now,
            )
            await connection.execute(
                "INSERT INTO support_presentations(view_token,footer_token,actor_id,ticket_id,"
                "original_message_id,requires_admin,phase,primary_job,fallback_job,markup_json,"
                "displayed_json,replaces_token,mark_seen,accessible_json,subject_hash) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(view_token) DO NOTHING",
                (
                    view.token,
                    footer.token,
                    view.actor_id,
                    frame.controls.state.params["ticket_id"],
                    message_id,
                    view.requires_admin,
                    "primary" if primary is not None else "fallback",
                    primary.id if primary is not None else None,
                    fallback.id,
                    ScreenPublisher.markup(frame.controls, footer.token).model_dump_json(),
                    json.dumps(
                        [[item.message_id, item.content_revision] for item in frame.displayed]
                    ),
                    replaces_token,
                    mark_seen,
                    json.dumps(
                        [
                            [item.source.id, item.source.content_revision]
                            for item in frame.entries
                            if item.accessible
                        ]
                    ),
                    frame.subject_hash,
                ),
            )
            await screen_receipts.begin(connection, view, message_id, now)
            if source is not None:
                await source.link(connection, view, message_id, now)
            return from_row(await find(connection, view.token))

    async def move(self, token: str, phase: PublicationPhase) -> Publication:
        if phase not in {"fallback", "failed", "ambiguous", "abandoned"}:
            raise ValueError("Invalid support presentation transition")
        async with self.database.transaction() as connection:
            current = await find(connection, token)
            if current["phase"] not in {"primary", "fallback", "controls"}:
                return from_row(current)
            if phase == "fallback" and current["phase"] != "primary":
                raise NavigationUnavailable()
            if phase == "fallback":
                primary = await store.job(connection, current["primary_job"])
                if primary.phase != "failed" or primary.outcome_code != "bad_request":
                    raise NavigationUnavailable()
            await connection.execute(
                "UPDATE support_presentations SET phase=? WHERE view_token=? "
                "AND phase IN ('primary','fallback','controls')",
                (phase, token),
            )
            if phase != "fallback":
                for column in ("primary_job", "fallback_job", "controls_job"):
                    await store.discard_unstarted(
                        connection, current[column], "presentation_stopped"
                    )
            return from_row(await find(connection, token))

    async def controls(self, view: View, footer_message_id: int, *, now: datetime) -> Publication:
        async with self.database.transaction() as connection:
            row = await find(connection, view.token)
            if row["phase"] != "fallback":
                return from_row(row)
            if (await store.job(connection, row["fallback_job"])).phase != "done":
                raise NavigationUnavailable()
            async with connection.execute(
                "SELECT result_message_id FROM telegram_delivery_steps "
                "WHERE job_id=? ORDER BY ordinal DESC LIMIT 1",
                (row["fallback_job"],),
            ) as cursor:
                last = await cursor.fetchone()
            if last is None or last[0] != footer_message_id:
                raise NavigationUnavailable()
            await active(connection, row, row["footer_token"], footer_message_id)
            job = await queue(
                connection,
                view,
                "controls",
                [
                    EditMessageReplyMarkup(
                        chat_id=view.actor_id,
                        message_id=footer_message_id,
                        reply_markup=InlineKeyboardMarkup.model_validate_json(row["markup_json"]),
                    )
                ],
                now,
            )
            await connection.execute(
                "UPDATE support_presentations SET phase='controls',controls_job=?,"
                "shown_message_id=? "
                "WHERE view_token=?",
                (job.id, footer_message_id, view.token),
            )
            return from_row(await find(connection, view.token))

    async def complete(self, actor: Actor, view: View, *, now: datetime) -> Publication:
        async with self.database.transaction() as connection:
            row = await find(connection, view.token)
            if actor.user_id != row["actor_id"] or (
                row["requires_admin"] and not actor.administrator
            ):
                raise NavigationUnavailable()
            if row["phase"] == "complete":
                return from_row(row)
            delivered = await confirmed_delivery(connection, row)
            await record_explicit_display(connection, row, actor, now)
            for column in ("primary_job", "fallback_job", "controls_job"):
                if row[column] != delivered.id:
                    await store.discard_unstarted(connection, row[column], "not_selected")
            cleanup = None
            if row["phase"] == "controls":
                await retire_context(connection, row["view_token"], now)
                cleanup = await queue(
                    connection,
                    view,
                    "cleanup",
                    [DeleteMessage(chat_id=view.actor_id, message_id=row["original_message_id"])],
                    now,
                )
            await connection.execute(
                "UPDATE support_presentations SET phase='complete',shown_message_id=?,"
                "completed_at=?,cleanup_job=? WHERE view_token=?",
                (
                    row["shown_message_id"] or row["original_message_id"],
                    to_timestamp(now),
                    cleanup.id if cleanup is not None else None,
                    view.token,
                ),
            )
            await artifacts.collect(connection, await find(connection, view.token), complete=True)
            await screen_receipts.confirmed_history(connection, view.token, now)
            await sender_intents.complete(connection, view.token, now)
            await notice_source.complete(connection, view.token, now)
            await original_cleanup.queue(connection, view.token, now)
            if row["replaces_token"] is not None:
                async with connection.execute(
                    "SELECT view_token FROM support_presentations "
                    "WHERE view_token=? OR footer_token=?",
                    (row["replaces_token"], row["replaces_token"]),
                ) as cursor:
                    previous = await cursor.fetchone()
                if previous is not None:
                    await deactivate_replaced(
                        connection,
                        previous[0],
                        keep_message_id=row["shown_message_id"] or row["original_message_id"],
                    )
                    await artifacts.release_in(
                        connection,
                        previous[0],
                        keep=row["shown_message_id"] or row["original_message_id"],
                        now=now,
                    )
            return from_row(await find(connection, view.token))


async def replacement_owner(
    connection: aiosqlite.Connection, token: str | None, actor_id: int
) -> None:
    if token is None:
        return
    async with connection.execute(
        "SELECT actor_id FROM navigation_views WHERE token=?", (token,)
    ) as cursor:
        previous = await cursor.fetchone()
    if previous is None or previous[0] != actor_id:
        raise NavigationUnavailable()


async def record_explicit_display(
    connection: aiosqlite.Connection, row: aiosqlite.Row, actor: Actor, now: datetime
) -> None:
    if row["mark_seen"]:
        displayed = tuple(Displayed(*item) for item in json.loads(row["displayed_json"]))
        await display.record(connection, actor, row["ticket_id"], displayed, now)


def frame_params(view: View, footer: View, frame: HistoryScreen) -> HistoryParams:
    if footer.actor_id != view.actor_id or footer.requires_admin != view.requires_admin:
        raise NavigationUnavailable()
    if not view.requires_admin and any(item.source.is_note for item in frame.entries):
        raise NavigationUnavailable()
    return HistoryParams.model_validate(frame.controls.state.params)


async def confirmed_delivery(connection: aiosqlite.Connection, row: aiosqlite.Row) -> Job:
    if row["phase"] not in {"primary", "controls"}:
        raise NavigationUnavailable()
    token = row["footer_token"] if row["phase"] == "controls" else row["view_token"]
    message_id = row["shown_message_id"] or row["original_message_id"]
    await active(connection, row, token, message_id)
    job_id = row["controls_job"] if row["phase"] == "controls" else row["primary_job"]
    if job_id is None:
        raise NavigationUnavailable()
    delivered = await store.job(connection, job_id)
    if delivered.phase != "done":
        raise NavigationUnavailable()
    return delivered


async def active(
    connection: aiosqlite.Connection, row: aiosqlite.Row, token: str, message_id: int
) -> None:
    async with connection.execute(
        "SELECT 1 FROM navigation_messages WHERE actor_id=? AND chat_id=? "
        "AND message_id=? AND active_token=?",
        (row["actor_id"], row["actor_id"], message_id, token),
    ) as cursor:
        if await cursor.fetchone() is None:
            raise NavigationUnavailable()


async def source_contexts(
    connection: aiosqlite.Connection, view: View, footer: View, now: datetime
) -> None:
    for candidate in (view, footer):
        async with connection.execute(
            "SELECT * FROM navigation_views WHERE token=? AND actor_id=? AND chat_id=? "
            "AND requires_admin=? AND closed_at IS NULL AND expires_at>?",
            (
                candidate.token,
                candidate.actor_id,
                candidate.actor_id,
                candidate.requires_admin,
                to_timestamp(now),
            ),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            raise NavigationUnavailable()
