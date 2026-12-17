"""Read the current due set without enqueueing, sending or caching panel expiry."""

import json
from dataclasses import dataclass, field
from datetime import datetime

from sui_bot.reminders.models import SCOPE, Policy, QueueItem
from sui_bot.reminders.reading import ReminderSource
from sui_bot.storage.database import Database


@dataclass(frozen=True)
class QueueSnapshot:
    observed_at: datetime
    rows: tuple[QueueItem, ...] = field(repr=False)


class ReminderQueue:
    def __init__(self, source: ReminderSource, database: Database) -> None:
        self.source, self.database = source, database

    async def read(self, policy: Policy, *, now: datetime) -> QueueSnapshot:
        observation = await self.source.observe(now=now)
        candidates = observation.candidates(policy)
        held: set[str] = set()
        # Use the shared durable send identity. Do not copy sent/failed flags to
        # a second table where a late failure could overwrite a confirmed send.
        # Bounded batches use the existing (scope, reference) unique index.
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            for offset in range(0, len(candidates), 128):
                references = [row.reference for row in candidates[offset : offset + 128]]
                async with connection.execute(
                    "SELECT reference FROM historical_reminder_marks "
                    "WHERE reference IN (SELECT value FROM json_each(?))",
                    (json.dumps(references),),
                ) as cursor:
                    held.update(row[0] for row in await cursor.fetchall())
                async with connection.execute(
                    "SELECT j.reference FROM telegram_delivery_jobs j "
                    "WHERE j.scope=? AND j.reference IN (SELECT value FROM json_each(?)) "
                    "AND EXISTS ("
                    "SELECT 1 FROM telegram_delivery_steps s WHERE s.job_id=j.id "
                    "AND s.phase<>'ready')",
                    (SCOPE, json.dumps(references)),
                ) as cursor:
                    held.update(row[0] for row in await cursor.fetchall())
                async with connection.execute(
                    "SELECT g.reference FROM reminder_generations g "
                    "WHERE g.reference IN (SELECT value FROM json_each(?)) "
                    "AND g.invalidated_at IS NULL AND EXISTS ("
                    "SELECT 1 FROM telegram_delivery_steps s WHERE s.job_id=g.send_job "
                    "AND s.phase<>'ready')",
                    (json.dumps(references),),
                ) as cursor:
                    held.update(row[0] for row in await cursor.fetchall())
        return QueueSnapshot(now, tuple(row for row in candidates if row.reference not in held))
