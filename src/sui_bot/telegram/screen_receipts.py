"""Bind compact edits atomically and retain prior UI until delivery is confirmed."""

from datetime import datetime

import aiosqlite

from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.repository import bind_context
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp


async def begin(
    connection: aiosqlite.Connection, view: View, message_id: int, now: datetime
) -> None:
    async with connection.execute(
        "SELECT active_token FROM navigation_messages "
        "WHERE actor_id=? AND chat_id=? AND message_id=?",
        (view.actor_id, view.actor_id, message_id),
    ) as cursor:
        previous = await cursor.fetchone()
    await connection.execute(
        "INSERT INTO screen_presentations(view_token,actor_id,message_id,phase,created_at) "
        "VALUES(?,?,?,'pending',?) ON CONFLICT(view_token) DO NOTHING",
        (view.token, view.actor_id, message_id, to_timestamp(now)),
    )
    if previous is not None and previous[0] != view.token:
        await connection.execute(
            "INSERT OR IGNORE INTO screen_replacement_sources(view_token,source_token) VALUES(?,?)",
            (view.token, previous[0]),
        )
        await connection.execute(
            "INSERT OR IGNORE INTO screen_replacement_sources(view_token,source_token) "
            "SELECT ?,r.source_token FROM screen_replacement_sources r "
            "JOIN screen_presentations p ON p.view_token=r.view_token "
            "WHERE p.view_token=? AND p.actor_id=? AND p.message_id=? AND p.phase='pending'",
            (view.token, previous[0], view.actor_id, message_id),
        )


async def confirmed_history(connection: aiosqlite.Connection, token: str, now: datetime) -> None:
    # The caller has validated the complete selected job and active primary/footer
    # in the same transaction. An old pre-migration completed history has no hold.
    await connection.execute(
        "UPDATE screen_presentations SET phase='complete',completed_at=? WHERE view_token=?",
        (to_timestamp(now), token),
    )


class ScreenReceipts:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def bind(
        self, view: View, message_id: int, *, now: datetime, administrator: bool
    ) -> None:
        async with self.database.transaction() as connection:
            await begin(connection, view, message_id, now)
            await bind_context(
                connection,
                view.token,
                view.actor_id,
                view.actor_id,
                message_id,
                now,
                administrator,
            )

    async def complete(self, view: View, message_id: int, *, now: datetime) -> None:
        async with self.database.transaction() as connection:
            cursor = await connection.execute(
                "UPDATE screen_presentations SET phase='complete',completed_at=? "
                "WHERE view_token=? AND actor_id=? AND message_id=? AND EXISTS("
                "SELECT 1 FROM navigation_messages n "
                "WHERE n.active_token=screen_presentations.view_token "
                "AND n.actor_id=screen_presentations.actor_id "
                "AND n.chat_id=screen_presentations.actor_id "
                "AND n.message_id=screen_presentations.message_id)",
                (to_timestamp(now), view.token, view.actor_id, message_id),
            )
            if cursor.rowcount != 1:
                raise NavigationUnavailable()
