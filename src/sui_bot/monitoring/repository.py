"""Business monitoring owns observations, never a financial or access command engine."""

import json
import sqlite3
from collections.abc import Collection
from datetime import datetime
from zoneinfo import ZoneInfo

from sui_bot.monitoring import reading
from sui_bot.monitoring.history import include_archive
from sui_bot.monitoring.models import MonitoringUnavailable, Period, Snapshot
from sui_bot.monitoring.periods import window
from sui_bot.storage.database import Database
from sui_bot.users.repository import TGID


class Monitoring:
    def __init__(self, database: Database, administrators: Collection[int]) -> None:
        self.database = database
        self.administrators = json.dumps(
            sorted({TGID.validate_python(actor) for actor in administrators})
        )

    async def read(self, period: Period, *, now: datetime, timezone: ZoneInfo) -> Snapshot:
        selected = window(period, now, timezone)
        try:
            async with self.database.connect() as connection:
                await connection.execute("BEGIN")
                money, executions = await include_archive(
                    connection,
                    selected,
                    self.administrators,
                    await reading.money(connection, selected, self.administrators),
                    await reading.executions(connection, selected, self.administrators),
                )
                return Snapshot(
                    selected,
                    await reading.users(connection, selected, self.administrators),
                    await reading.events(connection, selected, self.administrators),
                    money,
                    await reading.issued_trials(connection, selected, self.administrators),
                    executions,
                )
        except sqlite3.Error, ValueError, OverflowError:
            raise MonitoringUnavailable() from None
