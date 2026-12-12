"""Notice conversion selects its source and historical directory atomically."""

from dataclasses import dataclass, field
from datetime import datetime

import aiosqlite

from sui_bot.identifiers import positive
from sui_bot.navigation.models import NavigationUnavailable, View, ViewState
from sui_bot.navigation.repository import bind_context
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.support.history import HistoryScreen
from sui_bot.telegram.support.notices.models import ADMIN_NOTICE, NOTICE, NoticeUnavailable
from sui_bot.telegram.support.notices.transitions import find, retire_known
from sui_bot.telegram.support.params import (
    ADMIN_DIRECTORY,
    DIRECTORY,
    DirectoryParams,
    HistoryParams,
)


@dataclass(frozen=True)
class NoticeSource:
    notice_id: int
    directory: View = field(repr=False)

    def __post_init__(self) -> None:
        positive(self.notice_id)

    async def existing(
        self,
        connection: aiosqlite.Connection,
        view: View,
        frame: HistoryScreen,
        message_id: int,
        now: datetime,
    ) -> str | None:
        row = await find(connection, self.notice_id)
        params = HistoryParams.model_validate(frame.controls.state.params)
        administrative = view.requires_admin
        if (
            row["actor_id"] != view.actor_id
            or bool(row["requires_admin"]) != administrative
            or row["ticket_id"] != params.ticket_id
            or row["message_id"] != message_id
        ):
            raise NoticeUnavailable()
        if row["publication_token"] is not None:
            return str(row["publication_token"])
        directory = self.directory
        if (
            row["phase"] not in {"controls", "current", "failed"}
            or directory.actor_id != view.actor_id
            or directory.chat_id != view.actor_id
            or directory.requires_admin != administrative
            or directory.message_id != message_id
            or directory.state.route != (ADMIN_DIRECTORY if administrative else DIRECTORY)
            or params.directory_token != directory.token
            or view.parent_token != directory.token
        ):
            raise NoticeUnavailable()
        DirectoryParams.model_validate(directory.state.params)
        async with connection.execute(
            "SELECT state_json FROM navigation_views WHERE token=? AND actor_id=? "
            "AND requires_admin=? AND closed_at IS NULL AND expires_at>?",
            (directory.token, view.actor_id, administrative, to_timestamp(now)),
        ) as cursor:
            stored = await cursor.fetchone()
        if stored is None or ViewState.model_validate_json(stored[0]) != directory.state:
            raise NoticeUnavailable()
        return None

    async def link(
        self,
        connection: aiosqlite.Connection,
        view: View,
        message_id: int,
        now: datetime,
    ) -> None:
        row = await find(connection, self.notice_id)
        if row["publication_token"] is not None:
            raise NoticeUnavailable()
        async with connection.execute(
            "SELECT state_json FROM navigation_views WHERE token=? AND actor_id=? "
            "AND requires_admin=?",
            (row["view_token"], view.actor_id, view.requires_admin),
        ) as cursor:
            original = await cursor.fetchone()
        if original is None:
            raise NavigationUnavailable()
        notice_view = ViewState.model_validate_json(original[0])
        if notice_view.route != (ADMIN_NOTICE if view.requires_admin else NOTICE):
            raise NoticeUnavailable()
        await bind_context(
            connection,
            view.token,
            view.actor_id,
            view.actor_id,
            message_id,
            now,
            view.requires_admin,
            expected_token=row["view_token"],
        )
        await connection.execute(
            "UPDATE support_notices SET phase='opened',publication_token=?,directory_token=? "
            "WHERE id=? AND publication_token IS NULL",
            (view.token, self.directory.token, self.notice_id),
        )


async def complete(connection: aiosqlite.Connection, token: str, now: datetime) -> None:
    async with connection.execute(
        "SELECT old.* FROM support_notices opened JOIN support_notices old "
        "ON old.ticket_id=opened.ticket_id AND old.actor_id=opened.actor_id "
        "WHERE opened.publication_token=? AND opened.phase='opened' "
        "AND old.intent_id<opened.intent_id AND old.message_id IS NOT NULL "
        "AND old.phase IN ('current','controls','failed')",
        (token,),
    ) as cursor:
        previous = await cursor.fetchall()
    for row in previous:
        await retire_known(connection, row, now)
