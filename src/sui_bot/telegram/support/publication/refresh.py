"""Select one automatic refresh of a confirmed, still-current native history."""

from dataclasses import dataclass, field
from datetime import datetime

import aiosqlite

from sui_bot.navigation.models import NavigationUnavailable, View, ViewState
from sui_bot.navigation.repository import NavigationRepository, bind_context
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.support.history import HistoryScreen
from sui_bot.telegram.support.params import ADMIN_HISTORY, HISTORY, HistoryParams
from sui_bot.telegram.support.publication.refresh_checks import UNCHECKED


@dataclass(frozen=True)
class RefreshTarget:
    token: str = field(repr=False)
    actor_id: int = field(repr=False)
    message_id: int
    requires_admin: bool
    revision: int


async def changed(
    navigation: NavigationRepository, *, now: datetime, limit: int = 32
) -> tuple[RefreshTarget, ...]:
    if type(limit) is not int or not 1 <= limit <= 128:
        raise ValueError("Invalid automatic history batch size")
    async with (
        navigation.database.connect() as connection,
        connection.execute(
            "SELECT v.token,v.actor_id,v.message_id,v.requires_admin,t.revision "
            "FROM support_presentations p JOIN navigation_messages n "
            "ON n.active_token=p.view_token "
            "JOIN navigation_views v ON v.token=n.active_token "
            "JOIN support_tickets t ON t.id=p.ticket_id "
            "WHERE p.phase='complete' AND p.primary_job IS NOT NULL "
            "AND p.shown_message_id=p.original_message_id "
            "AND v.closed_at IS NULL AND v.expires_at>? "
            "AND json_extract(v.state_json,'$.params.presentation')='native' "
            "AND (t.revision>json_extract(v.state_json,'$.params.revision') OR EXISTS ("
            "SELECT 1 FROM json_each(p.displayed_json) d JOIN support_messages m "
            "ON m.id=json_extract(d.value,'$[0]') WHERE m.content_type='album' "
            "AND m.content_revision>json_extract(d.value,'$[1]'))) "
            "AND NOT EXISTS(SELECT 1 FROM support_presentations next "
            "WHERE next.refresh_source_token=p.view_token) "
            + UNCHECKED
            + "ORDER BY p.rowid LIMIT ?",
            (to_timestamp(now), limit),
        ) as cursor,
    ):
        return tuple(
            RefreshTarget(row[0], row[1], row[2], bool(row[3]), row[4])
            for row in await cursor.fetchall()
        )


@dataclass(frozen=True)
class HistoryRefreshSource:
    token: str = field(repr=False)

    async def existing(
        self,
        connection: aiosqlite.Connection,
        view: View,
        frame: HistoryScreen,
        message_id: int,
        now: datetime,
    ) -> str | None:
        params = HistoryParams.model_validate(frame.controls.state.params)
        async with connection.execute(
            "SELECT v.state_json,p.* FROM support_presentations p "
            "JOIN navigation_views v ON v.token=p.view_token WHERE p.view_token=? "
            "AND p.actor_id=? AND p.requires_admin=? AND p.ticket_id=? "
            "AND p.original_message_id=? AND p.phase='complete' "
            "AND p.shown_message_id=p.original_message_id AND p.primary_job IS NOT NULL "
            "AND v.closed_at IS NULL AND v.expires_at>?",
            (
                self.token,
                view.actor_id,
                view.requires_admin,
                params.ticket_id,
                message_id,
                to_timestamp(now),
            ),
        ) as cursor:
            previous = await cursor.fetchone()
        if previous is None or params.presentation != "native" or frame.native() is None:
            raise NavigationUnavailable()
        expected = ADMIN_HISTORY if view.requires_admin else HISTORY
        state = ViewState.model_validate_json(previous["state_json"])
        original = HistoryParams.model_validate(state.params)
        if state.route != expected or original.presentation != "native":
            raise NavigationUnavailable()
        if (original.before, original.directory_token) != (params.before, params.directory_token):
            raise NavigationUnavailable()
        async with connection.execute(
            "SELECT view_token FROM support_presentations WHERE refresh_source_token=?",
            (self.token,),
        ) as cursor:
            selected = await cursor.fetchone()
        return selected[0] if selected is not None else None

    async def link(
        self,
        connection: aiosqlite.Connection,
        view: View,
        message_id: int,
        now: datetime,
    ) -> None:
        await bind_context(
            connection,
            view.token,
            view.actor_id,
            view.actor_id,
            message_id,
            now,
            view.requires_admin,
            expected_token=self.token,
        )
        cursor = await connection.execute(
            "UPDATE support_presentations SET refresh_source_token=? "
            "WHERE view_token=? AND mark_seen=0",
            (self.token, view.token),
        )
        if cursor.rowcount != 1:
            raise NavigationUnavailable()
