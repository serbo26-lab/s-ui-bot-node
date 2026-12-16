"""Transaction-local delivery identity, ordered claims and compare-and-set results."""

import hashlib
import json
import re
from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.storage.timestamps import from_timestamp, to_timestamp
from sui_bot.telegram.delivery.models import (
    Claim,
    DeliveryConflict,
    DeliveryUnavailable,
    Job,
    Phase,
)
from sui_bot.telegram.delivery.requests import FIXED_TARGET

LEASE_TIME = timedelta(minutes=2)
MAX_ATTEMPTS = 3


async def enqueue(
    connection: aiosqlite.Connection,
    scope: str,
    reference: str,
    recipient_id: int,
    requests: list[tuple[str, str]],
    now: datetime,
) -> Job:
    if not re.fullmatch(r"[a-z][a-z0-9_.]{0,63}", scope) or not re.fullmatch(
        r"[a-zA-Z0-9_.:-]{1,128}", reference
    ):
        raise ValueError("Invalid delivery source identity")
    if not 1 <= len(requests) <= 128:
        raise ValueError("A delivery plan requires one to 128 requests")
    fingerprint = hashlib.sha256(json.dumps([recipient_id, requests]).encode()).hexdigest()
    async with connection.execute(
        "SELECT id,request_hash FROM telegram_delivery_jobs WHERE scope=? AND reference=?",
        (scope, reference),
    ) as cursor:
        row = await cursor.fetchone()
    if row is not None:
        if row["request_hash"] != fingerprint:
            raise DeliveryConflict()
        return await job(connection, row["id"])
    job_id = uuid4().hex
    await connection.execute(
        "INSERT INTO telegram_delivery_jobs(id,scope,reference,recipient_id,"
        "request_hash,created_at) "
        "VALUES(?,?,?,?,?,?)",
        (job_id, scope, reference, recipient_id, fingerprint, to_timestamp(now)),
    )
    await connection.executemany(
        "INSERT INTO telegram_delivery_steps(job_id,ordinal,request_name,request_json,not_before) "
        "VALUES(?,?,?,?,?)",
        [
            (job_id, ordinal, *request, to_timestamp(now))
            for ordinal, request in enumerate(requests)
        ],
    )
    return await job(connection, job_id)


async def job(connection: aiosqlite.Connection, job_id: str) -> Job:
    async with connection.execute(
        "SELECT * FROM telegram_delivery_jobs WHERE id=?", (job_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise DeliveryUnavailable()
    async with connection.execute(
        "SELECT phase,outcome_code FROM telegram_delivery_steps WHERE job_id=? ORDER BY ordinal",
        (job_id,),
    ) as cursor:
        steps = list(await cursor.fetchall())
    phases = [item[0] for item in steps]
    phase: Phase = next((value for value in phases if value != "done"), "done")
    return Job(
        row["id"],
        row["scope"],
        row["reference"],
        row["recipient_id"],
        from_timestamp(row["created_at"]),
        phase,
        len(phases),
        phases.count("done"),
        next((item[1] for item in steps if item[0] != "done"), None),
    )


async def claim(connection: aiosqlite.Connection, job_id: str, now: datetime) -> Claim | None:
    current = await recover(connection, job_id, now)
    row = await first_step(connection, job_id)
    timestamp = to_timestamp(now)
    if row is None or row["phase"] != "ready" or row["not_before"] > timestamp:
        return None
    if row["attempts"] >= MAX_ATTEMPTS:
        await terminal(connection, job_id, row["ordinal"], "failed", "attempts_exhausted")
        return None
    lease = uuid4().hex
    await connection.execute(
        "UPDATE telegram_delivery_steps SET phase='inflight',lease=?,lease_until=?,"
        "attempts=attempts+1 WHERE job_id=? AND ordinal=?",
        (lease, to_timestamp(now + LEASE_TIME), job_id, row["ordinal"]),
    )
    return Claim(
        job_id,
        row["ordinal"],
        lease,
        row["request_name"],
        row["request_json"],
        current.recipient_id,
        row["attempts"] + 1,
    )


async def first_step(connection: aiosqlite.Connection, job_id: str) -> aiosqlite.Row | None:
    async with connection.execute(
        "SELECT * FROM telegram_delivery_steps WHERE job_id=? AND phase<>'done' "
        "ORDER BY ordinal LIMIT 1",
        (job_id,),
    ) as cursor:
        return await cursor.fetchone()


async def recover(connection: aiosqlite.Connection, job_id: str, now: datetime) -> Job:
    current = await job(connection, job_id)
    row = await first_step(connection, job_id)
    if row is None or row["phase"] != "inflight" or row["lease_until"] > to_timestamp(now):
        return current
    fixed = row["request_name"] in FIXED_TARGET
    await terminal(
        connection,
        job_id,
        row["ordinal"],
        "ready" if fixed else "ambiguous",
        "retry_after_interruption" if fixed else "interrupted_send",
    )
    return await job(connection, job_id)


async def terminal(
    connection: aiosqlite.Connection, job_id: str, ordinal: int, phase: Phase, code: str
) -> None:
    await connection.execute(
        "UPDATE telegram_delivery_steps SET phase=?,lease=NULL,lease_until=NULL,outcome_code=? "
        "WHERE job_id=? AND ordinal=?",
        (phase, code, job_id, ordinal),
    )


async def discard_unstarted(
    connection: aiosqlite.Connection, job_id: str | None, code: str
) -> None:
    if job_id is not None:
        await connection.execute(
            "UPDATE telegram_delivery_steps SET phase='failed',outcome_code=? "
            "WHERE job_id=? AND phase='ready'",
            (code, job_id),
        )


async def finish(
    connection: aiosqlite.Connection,
    claim: Claim,
    phase: Phase,
    code: str,
    *,
    message_id: int | None = None,
    not_before: datetime,
) -> None:
    async with connection.execute(
        "UPDATE telegram_delivery_steps SET phase=?,lease=NULL,lease_until=NULL,"
        "result_message_id=?,outcome_code=?,not_before=? "
        "WHERE job_id=? AND ordinal=? AND phase='inflight' AND lease=?",
        (
            phase,
            message_id,
            code,
            to_timestamp(not_before),
            claim.job_id,
            claim.ordinal,
            claim.lease,
        ),
    ) as cursor:
        if cursor.rowcount != 1:
            raise DeliveryUnavailable()


async def release_before_send(
    connection: aiosqlite.Connection,
    claim: Claim,
    code: str,
    *,
    revoked: bool,
    now: datetime,
) -> None:
    """Refund only the owned claim whose caller has not entered Telegram I/O."""
    async with connection.execute(
        "UPDATE telegram_delivery_steps SET phase=?,lease=NULL,lease_until=NULL,"
        "attempts=attempts-1,outcome_code=?,not_before=? "
        "WHERE job_id=? AND ordinal=? AND phase='inflight' AND lease=? "
        "AND attempts=? AND result_message_id IS NULL",
        (
            "failed" if revoked else "ready",
            code,
            to_timestamp(now),
            claim.job_id,
            claim.ordinal,
            claim.lease,
            claim.attempt,
        ),
    ) as cursor:
        if cursor.rowcount != 1:
            raise DeliveryUnavailable()
