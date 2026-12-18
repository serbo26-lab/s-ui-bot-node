"""Associate native service commands with immutable outcomes in bot SQL."""

from collections.abc import Awaitable
from datetime import UTC, datetime
from enum import StrEnum

import aiosqlite

from sui_bot.integrations.panel.errors import PanelCommandOutcomeUnknown, PanelError
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp


class Operation(StrEnum):
    APPLICATION = "application"
    CORRECTION = "correction"
    MAINTENANCE = "maintenance"


class Outcome(StrEnum):
    ACKNOWLEDGED = "acknowledged"
    UNKNOWN = "unknown"
    REJECTED = "rejected"


REVIEW = {
    Operation.APPLICATION: "UPDATE commercial_access_applications SET phase='needs_review' "
    "WHERE order_id=? AND phase='claimed'",
    Operation.CORRECTION: "UPDATE service_corrections SET phase='review' "
    "WHERE order_id=? AND phase='claimed'",
    Operation.MAINTENANCE: "UPDATE access_maintenance SET phase='review' "
    "WHERE id=? AND phase='claimed'",
}


def identifiers(operation: Operation, key: str | int) -> tuple[str | int | None, ...]:
    return (
        key if operation == Operation.APPLICATION else None,
        key if operation == Operation.CORRECTION else None,
        key if operation == Operation.MAINTENANCE else None,
    )


async def recorded(
    conn: aiosqlite.Connection, operation: Operation, key: str | int
) -> Outcome | None:
    async with conn.execute(
        "SELECT outcome FROM native_edit_receipts "
        "WHERE application=? OR correction=? OR maintenance=?",
        identifiers(operation, key),
    ) as cur:
        row = await cur.fetchone()
    return Outcome(row[0]) if row else None


async def issued(db: Database, operation: Operation, key: str | int) -> bool:
    async with db.connect() as conn:
        return await recorded(conn, operation, key) in {Outcome.ACKNOWLEDGED, Outcome.UNKNOWN}


async def send(
    db: Database, operation: Operation, key: str | int, command: Awaitable[None]
) -> Outcome:
    try:
        await command
    except PanelCommandOutcomeUnknown:
        result = Outcome.UNKNOWN
    except PanelError:
        result = Outcome.REJECTED
    else:
        result = Outcome.ACKNOWLEDGED
    async with db.transaction() as conn:
        await conn.execute(
            "INSERT INTO native_edit_receipts"
            "(application,correction,maintenance,outcome,recorded_at) "
            "VALUES(?,?,?,?,?)",
            (*identifiers(operation, key), result, to_timestamp(datetime.now(UTC))),
        )
        if result == Outcome.REJECTED:
            await conn.execute(REVIEW[operation], (key,))
    return result
