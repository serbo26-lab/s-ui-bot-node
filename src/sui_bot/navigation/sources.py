"""Recheck an actual bound navigation source inside a feature transaction."""

from datetime import datetime

import aiosqlite

from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.storage.timestamps import to_timestamp


async def require_current(connection: aiosqlite.Connection, view: View, *, now: datetime) -> None:
    async with connection.execute(
        "SELECT 1 FROM navigation_messages n JOIN navigation_views v ON v.token=n.active_token "
        "WHERE v.token=? AND v.actor_id=? AND v.chat_id=? AND v.message_id=? "
        "AND n.actor_id=v.actor_id AND n.chat_id=v.chat_id AND n.message_id=v.message_id "
        "AND v.requires_admin=? AND v.closed_at IS NULL AND v.expires_at>?",
        (
            view.token,
            view.actor_id,
            view.chat_id,
            view.message_id,
            view.requires_admin,
            to_timestamp(now),
        ),
    ) as cursor:
        if await cursor.fetchone() is None:
            raise NavigationUnavailable()
