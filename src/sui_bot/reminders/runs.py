"""One leased pass combines manual and scheduled work without reusing stale owners."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import uuid4

import aiosqlite

from sui_bot.navigation.models import View
from sui_bot.navigation.sources import require_current
from sui_bot.reminders.outgoing import NoticeUnavailable
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp

RunSource = Literal["manual", "automatic"]


@dataclass(frozen=True)
class RunClaim:
    id: int
    lease: str
    actor_id: int | None


async def request(
    connection: aiosqlite.Connection,
    source: RunSource,
    reference: str,
    now: datetime,
    actor: int | None = None,
) -> int:
    await connection.execute(
        "INSERT INTO reminder_runs(source,reference,actor_id,phase,requested_at) "
        "VALUES(?,?,?,'requested',?) ON CONFLICT(source,reference) DO NOTHING",
        (source, reference, actor, to_timestamp(now)),
    )
    async with connection.execute(
        "SELECT id,actor_id FROM reminder_runs WHERE source=? AND reference=?", (source, reference)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None or row["actor_id"] != actor:
        raise NoticeUnavailable()
    return int(row["id"])


class ReminderRuns:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def manual(self, view: View, *, now: datetime) -> int:
        if not view.requires_admin or view.state.route != "admin.reminders.send":
            raise NoticeUnavailable()
        async with self.database.transaction() as connection:
            await require_current(connection, view, now=now)
            return await request(connection, "manual", view.token, now, view.actor_id)

    async def automatic(self, *, now: datetime) -> int:
        # A slot is a scheduled observation identity, never an expiry-stage
        # dedup key. Restart cannot create another pass for this five-minute slot.
        reference = str(to_timestamp(now) // 300_000_000)
        async with self.database.transaction() as connection:
            return await request(connection, "automatic", reference, now)

    async def claim(self, *, now: datetime) -> RunClaim | None:
        timestamp = to_timestamp(now)
        async with self.database.transaction() as connection:
            await connection.execute(
                "UPDATE reminder_runs SET phase='interrupted',lease=NULL,lease_until=NULL,"
                "finished_at=?,error_code='interrupted' WHERE phase='running' AND lease_until<=?",
                (timestamp, timestamp),
            )
            async with connection.execute(
                "SELECT 1 FROM reminder_runs WHERE phase='running'"
            ) as cursor:
                if await cursor.fetchone() is not None:
                    return None
            async with connection.execute(
                "SELECT id,actor_id FROM reminder_runs WHERE phase='requested' "
                "ORDER BY (source='manual') DESC,id LIMIT 1"
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                return None
            lease = uuid4().hex
            await connection.execute(
                "UPDATE reminder_runs SET phase='running',lease=?,lease_until=?,started_at=? "
                "WHERE id=?",
                (lease, to_timestamp(now + timedelta(minutes=5)), timestamp, row["id"]),
            )
            return RunClaim(row["id"], lease, row["actor_id"])

    async def progress(
        self, claim: RunClaim, candidates: int, rejected: int, *, now: datetime
    ) -> None:
        async with self.database.transaction() as connection:
            await self.require(connection, claim, now)
            await connection.execute(
                "UPDATE reminder_runs SET candidates=?,rejected=?,observed_at=? WHERE id=?",
                (candidates, rejected, to_timestamp(now), claim.id),
            )

    @staticmethod
    async def require(connection: aiosqlite.Connection, claim: RunClaim, now: datetime) -> None:
        async with connection.execute(
            "SELECT 1 FROM reminder_runs WHERE id=? AND phase='running' "
            "AND lease=? AND lease_until>?",
            (claim.id, claim.lease, to_timestamp(now)),
        ) as cursor:
            if await cursor.fetchone() is None:
                raise NoticeUnavailable()
        await connection.execute(
            "UPDATE reminder_runs SET lease_until=? WHERE id=? AND lease=?",
            (to_timestamp(now + timedelta(minutes=5)), claim.id, claim.lease),
        )

    async def finish(self, claim: RunClaim, *, now: datetime, error: str | None = None) -> None:
        async with self.database.transaction() as connection:
            await self.require(connection, claim, now)
            await connection.execute(
                "UPDATE reminder_runs SET phase=?,finished_at=?,error_code=?,lease=NULL,"
                "lease_until=NULL WHERE id=?",
                ("failed" if error else "complete", to_timestamp(now), error, claim.id),
            )
