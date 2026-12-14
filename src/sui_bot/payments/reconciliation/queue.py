"""One merchant-scoped queue handles callback signals and independent scheduled reads."""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

import aiosqlite

from sui_bot.integrations.platega.models import identifier
from sui_bot.payments.reconciliation.models import Claim, Code, LeaseLost, Work
from sui_bot.storage.timestamps import from_timestamp, to_timestamp

MIN_GAP = timedelta(seconds=5)
LEASE_DURATION = timedelta(seconds=120)


def decode(row: aiosqlite.Row) -> Work:
    return Work(
        identifier(row["merchant_id"]),
        identifier(row["transaction_id"]),
        row["requested_generation"],
        row["completed_generation"],
        row["latest_event_id"],
        from_timestamp(row["next_attempt_at"]),
        row["lease_token"],
        row["lease_generation"],
        from_timestamp(row["lease_until"]) if row["lease_until"] is not None else None,
        row["attempt_count"],
        row["failure_streak"],
        Code(row["last_code"]) if row["last_code"] is not None else None,
        from_timestamp(row["last_finished_at"]) if row["last_finished_at"] is not None else None,
    )


async def get(
    connection: aiosqlite.Connection, merchant_id: UUID, transaction_id: UUID
) -> Work | None:
    async with connection.execute(
        "SELECT * FROM platega_reconciliation_signals WHERE merchant_id=? AND transaction_id=?",
        (str(identifier(merchant_id)), str(identifier(transaction_id))),
    ) as cursor:
        row = await cursor.fetchone()
    return decode(row) if row is not None else None


async def request(
    connection: aiosqlite.Connection,
    merchant_id: UUID,
    transaction_id: UUID,
    event_id: int,
    now: datetime,
) -> None:
    timestamp = to_timestamp(now)
    await connection.execute(
        "INSERT INTO platega_reconciliation_signals(merchant_id,transaction_id,"
        "requested_generation,requested_at,latest_event_id,next_attempt_at) VALUES(?,?,1,?,?,?) "
        "ON CONFLICT(merchant_id,transaction_id) DO UPDATE SET "
        "requested_generation=requested_generation+1,requested_at=MAX(requested_at,excluded.requested_at),"
        "latest_event_id=excluded.latest_event_id,next_attempt_at=MIN(next_attempt_at,"
        "MAX(excluded.next_attempt_at,COALESCE(last_finished_at+?,excluded.next_attempt_at)))",
        (
            str(merchant_id),
            str(transaction_id),
            timestamp,
            event_id,
            timestamp,
            int(MIN_GAP.total_seconds() * 1_000_000),
        ),
    )


async def claim(
    connection: aiosqlite.Connection,
    merchant_id: UUID,
    now: datetime,
    transaction_id: UUID | None = None,
) -> Claim | None:
    merchant, timestamp = identifier(merchant_id), to_timestamp(now)
    params: list[str | int] = [str(merchant), timestamp, timestamp]
    where = " AND transaction_id=?" if transaction_id is not None else ""
    if transaction_id is not None:
        params.append(str(identifier(transaction_id)))
    async with connection.execute(
        "SELECT * FROM platega_reconciliation_signals WHERE merchant_id=? AND next_attempt_at<=? "
        "AND (lease_token IS NULL OR lease_until<=?)"
        + where
        + " ORDER BY next_attempt_at,transaction_id LIMIT 1",
        params,
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    current = decode(row)
    token, until = uuid4().hex, now + LEASE_DURATION
    await connection.execute(
        "UPDATE platega_reconciliation_signals SET lease_token=?,lease_generation=?,lease_until=?,"
        "attempt_count=attempt_count+1 WHERE merchant_id=? AND transaction_id=?",
        (
            token,
            current.requested_generation,
            to_timestamp(until),
            str(merchant),
            str(current.transaction_id),
        ),
    )
    return Claim(merchant, current.transaction_id, token, current.requested_generation, until)


async def require(connection: aiosqlite.Connection, selected: Claim) -> Work:
    current = await get(connection, selected.merchant_id, selected.transaction_id)
    if current is None or (current.lease_token, current.lease_generation) != (
        selected.token,
        selected.generation,
    ):
        raise LeaseLost()
    return current


async def finish(
    connection: aiosqlite.Connection,
    selected: Claim,
    code: Code,
    now: datetime,
    *,
    delay: timedelta,
) -> None:
    current = await require(connection, selected)
    success = code == Code.MATCHED
    due = now + delay
    if current.requested_generation > selected.generation:
        due = min(due, now + MIN_GAP)
    await connection.execute(
        "UPDATE platega_reconciliation_signals "
        "SET completed_generation=MAX(completed_generation,?),"
        "next_attempt_at=?,lease_token=NULL,lease_generation=NULL,lease_until=NULL,"
        "last_finished_at=MAX(COALESCE(last_finished_at,?),?),last_code=?,failure_streak=? "
        "WHERE merchant_id=? AND transaction_id=?",
        (
            selected.generation if success else current.completed_generation,
            to_timestamp(due),
            to_timestamp(now),
            to_timestamp(now),
            code.value,
            0 if success else current.failure_streak + 1,
            str(selected.merchant_id),
            str(selected.transaction_id),
        ),
    )
