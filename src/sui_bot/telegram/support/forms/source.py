"""Saved form source uses the shared publication transaction boundary."""

from dataclasses import dataclass, field
from datetime import datetime

import aiosqlite

from sui_bot.navigation.models import View
from sui_bot.telegram.support.forms import intents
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
        return await intents.existing(connection, self.form_id, view, frame)

    async def link(
        self,
        connection: aiosqlite.Connection,
        view: View,
        message_id: int,
        now: datetime,
    ) -> None:
        await intents.link(connection, self.form_id, view, message_id, now)
