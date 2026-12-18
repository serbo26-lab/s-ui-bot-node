"""Read delivery and run facts without an independent mutable success registry."""

from dataclasses import dataclass
from enum import StrEnum

import aiosqlite

from sui_bot.reminders import admission, archive
from sui_bot.reminders.archive import ArchiveRow
from sui_bot.reminders.outgoing import Generation
from sui_bot.storage.database import Database
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import Job

LATEST = """WITH latest AS (
    SELECT g.*, (SELECT s.phase FROM telegram_delivery_steps s
        WHERE s.job_id=g.send_job AND s.phase<>'done' ORDER BY s.ordinal LIMIT 1) AS pending
    FROM reminder_generations g
) """


class HistoryKind(StrEnum):
    SENT = "sent"
    ERRORS = "errors"
    RUNS = "runs"
    ARCHIVE = "archive"


@dataclass(frozen=True)
class DeliveryRow:
    generation: Generation
    job: Job


@dataclass(frozen=True)
class RunRow:
    id: int
    source: str
    phase: str
    requested_at: int
    candidates: int | None
    rejected: int
    error_code: str | None
    deliveries: int


@dataclass(frozen=True)
class HistoryPage:
    kind: HistoryKind
    page: int
    pages: int
    total: int
    deliveries: tuple[DeliveryRow, ...] = ()
    runs: tuple[RunRow, ...] = ()
    archived: tuple[ArchiveRow, ...] = ()


class ReminderHistory:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def counts(self) -> dict[str, int]:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            async with connection.execute(
                LATEST + "SELECT COUNT(*) AS decisions,"
                "COALESCE(SUM(pending IS NULL),0) AS sent,"
                "COALESCE(SUM(pending IN ('failed','ambiguous') "
                "AND invalidated_at IS NULL),0) AS errors,"
                "COALESCE(SUM(pending IN ('ready','inflight') "
                "AND invalidated_at IS NULL),0) AS pending,"
                "COALESCE(SUM(invalidated_at IS NOT NULL),0) AS invalidated FROM latest"
            ) as cursor:
                row = await cursor.fetchone()
            assert row is not None
            counts = dict(row)
            async with connection.execute(
                "SELECT COUNT(*) FROM reminder_runs WHERE phase='failed'"
            ) as cursor:
                failed = await cursor.fetchone()
                assert failed is not None
                counts["failed_runs"] = failed[0]
            return counts

    async def page(self, kind: HistoryKind, page: int) -> HistoryPage:
        if type(page) is not int or page < 0:
            raise ValueError("Invalid reminder history page")
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            if kind == HistoryKind.ARCHIVE:
                selected, pages, total, archived_rows = await archive.page(connection, page)
                return HistoryPage(kind, selected, pages, total, archived=archived_rows)
            if kind == HistoryKind.RUNS:
                return await self._runs(connection, page)
            where = (
                "pending IS NULL"
                if kind == HistoryKind.SENT
                else "pending IN ('failed','ambiguous')"
            )
            async with connection.execute(
                LATEST + "SELECT COUNT(*) FROM latest WHERE " + where
            ) as cursor:
                count = await cursor.fetchone()
                assert count is not None
                total = int(count[0])
            pages = max(1, (total + 7) // 8)
            page = min(page, pages - 1)
            async with connection.execute(
                LATEST
                + "SELECT * FROM latest WHERE "
                + where
                + " ORDER BY id DESC LIMIT 8 OFFSET ?",
                (page * 8,),
            ) as cursor:
                rows = await cursor.fetchall()
            deliveries = [
                DeliveryRow(
                    admission.generation_from(row), await store.job(connection, row["send_job"])
                )
                for row in rows
            ]
            return HistoryPage(kind, page, pages, total, tuple(deliveries))

    @staticmethod
    async def _runs(connection: aiosqlite.Connection, page: int) -> HistoryPage:
        async with connection.execute("SELECT COUNT(*) FROM reminder_runs") as cursor:
            count = await cursor.fetchone()
            assert count is not None
            total = int(count[0])
        pages = max(1, (total + 7) // 8)
        page = min(page, pages - 1)
        async with connection.execute(
            "SELECT r.*, (SELECT COUNT(*) FROM reminder_run_items i "
            "WHERE i.run_id=r.id) AS deliveries "
            "FROM reminder_runs r ORDER BY r.id DESC LIMIT 8 OFFSET ?",
            (page * 8,),
        ) as cursor:
            rows = await cursor.fetchall()
        return HistoryPage(
            HistoryKind.RUNS,
            page,
            pages,
            total,
            runs=tuple(
                RunRow(
                    row["id"],
                    row["source"],
                    row["phase"],
                    row["requested_at"],
                    row["candidates"],
                    row["rejected"],
                    row["error_code"],
                    row["deliveries"],
                )
                for row in rows
            ),
        )
