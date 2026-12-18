"""Idempotent observations retain no message body, search query, URL or native payload."""

from collections.abc import Collection
from datetime import datetime

from sui_bot.identifiers import positive
from sui_bot.monitoring.models import Event, MonitoringUnavailable
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.users.repository import TGID


def kinds(values: Collection[Event]) -> tuple[str, ...]:
    if any(not isinstance(value, Event) for value in values):
        raise ValueError("Only agreed monitoring observations are accepted")
    return tuple(sorted({value.value for value in values}))


class Observations:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def activate(self, values: Collection[Event], *, now: datetime) -> None:
        selected, timestamp = kinds(values), to_timestamp(now)
        async with self.database.transaction() as connection:
            await connection.executemany(
                "INSERT INTO monitoring_sources(kind,started_at) VALUES(?,?) "
                "ON CONFLICT(kind) DO NOTHING",
                ((value, timestamp) for value in selected),
            )

    async def record(
        self, value: Event, telegram_id: int, update_id: int, *, now: datetime
    ) -> bool:
        selected = kinds((value,))[0]
        actor, timestamp = TGID.validate_python(telegram_id), to_timestamp(now)
        # Telegram permits update zero; the shared positive validator handles all other values.
        if type(update_id) is not int or update_id < 0:
            raise ValueError("A Telegram update identity is required")
        if update_id:
            positive(update_id)
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT started_at FROM monitoring_sources WHERE kind=?", (selected,)
            ) as cursor:
                source = await cursor.fetchone()
            if source is None or timestamp < source[0]:
                raise MonitoringUnavailable()
            cursor = await connection.execute(
                "INSERT INTO monitoring_events(kind,telegram_id,update_id,observed_at) "
                "VALUES(?,?,?,?) ON CONFLICT(kind,telegram_id,update_id) DO NOTHING",
                (selected, actor, update_id, timestamp),
            )
            return cursor.rowcount == 1
