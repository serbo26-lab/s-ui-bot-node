"""Saved form source uses the shared publication transaction boundary."""

from dataclasses import dataclass, field
from datetime import datetime

import aiosqlite

from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.support.forms import intents
from sui_bot.telegram.support.forms.binding import source_token
from sui_bot.telegram.support.history import HistoryScreen


@dataclass(frozen=True)
class FormSource:
    form_id: str = field(repr=False)

    async def existing(
        self,
        connection: aiosqlite.Connection,
        view: View,
        frame: HistoryScreen,
        message_id: int,
        now: datetime,
    ) -> str | None:
        known = await intents.existing(connection, self.form_id, view, frame)
        if known is not None:
            return known
        async with connection.execute(
            "SELECT v.token FROM support_forms f JOIN navigation_views v ON v.token=f.origin_token "
            "WHERE f.id=? AND v.actor_id=? AND v.chat_id=? AND v.message_id=? "
            "AND v.closed_at IS NULL AND v.expires_at>?",
            (self.form_id, view.actor_id, view.actor_id, message_id, to_timestamp(now)),
        ) as cursor:
            origin = await cursor.fetchone()
        if origin is None:
            raise NavigationUnavailable()
        await source_token(connection, self.form_id, view.actor_id, origin[0], message_id)
        return None

    async def link(
        self,
        connection: aiosqlite.Connection,
        view: View,
        message_id: int,
        now: datetime,
    ) -> None:
        await intents.link(connection, self.form_id, view, message_id, now)
