"""A source selects and binds one history plan in the publication transaction."""

from datetime import datetime
from typing import Protocol

import aiosqlite

from sui_bot.navigation.models import View
from sui_bot.telegram.support.history import HistoryScreen


class PublicationSource(Protocol):
    async def existing(
        self,
        connection: aiosqlite.Connection,
        view: View,
        frame: HistoryScreen,
        message_id: int,
        now: datetime,
    ) -> str | None: ...

    async def link(
        self,
        connection: aiosqlite.Connection,
        view: View,
        message_id: int,
        now: datetime,
    ) -> None: ...
