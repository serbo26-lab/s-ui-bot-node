"""Mutable scheduling never supplies proof of entitlement or financial settlement."""

from datetime import datetime

import aiosqlite

from sui_bot.applications.dispatch_models import ApplicationClaim, DispatchCode
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import to_timestamp


async def get(connection: aiosqlite.Connection, order_id: str) -> aiosqlite.Row:
    async with connection.execute(
        "SELECT * FROM paid_application_work WHERE order_id=?", (order_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise StoredDataError("Paid application has no durable transport work")
    return row


async def owns(connection: aiosqlite.Connection, claim: ApplicationClaim) -> bool:
    async with connection.execute(
        "SELECT 1 FROM paid_application_work w "
        "JOIN paid_application_claims c ON c.token=w.lease_token AND c.order_id=w.order_id "
        "WHERE w.order_id=? AND w.lease_token=? AND w.generation=? AND w.lease_until=? "
        "AND c.generation=w.generation AND c.action=? AND c.attempt_id=?",
        (
            claim.prepared.order_id,
            claim.token,
            claim.generation,
            to_timestamp(claim.lease_until),
            claim.action,
            claim.prepared.request.execution.attempt_id,
        ),
    ) as cursor:
        return await cursor.fetchone() is not None


async def finish(
    connection: aiosqlite.Connection,
    order_id: str,
    action: str,
    code: DispatchCode,
    now: datetime,
    *,
    failures: int = 0,
) -> None:
    await connection.execute(
        "UPDATE paid_application_work SET action=?,last_code=?,lease_token=NULL,lease_until=NULL,"
        "failure_streak=?,next_attempt_at=? WHERE order_id=?",
        (action, code.value, failures, to_timestamp(now), order_id),
    )
