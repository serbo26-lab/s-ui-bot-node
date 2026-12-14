"""Immutable provider-read facts use system provenance, not a fictional human actor."""

import hashlib
from datetime import datetime
from uuid import UUID

import aiosqlite

from sui_bot.integrations.platega.models import CorrelatedTransaction, identifier
from sui_bot.payments.reconciliation.models import Claim, Code, ReadAttempt
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


def decode(row: aiosqlite.Row) -> ReadAttempt:
    encoded = row["evidence_json"]
    evidence = None
    if encoded is not None:
        if hashlib.sha256(encoded.encode()).hexdigest() != row["evidence_hash"]:
            raise RuntimeError("Stored provider read integrity differs")
        evidence = CorrelatedTransaction.model_validate_json(encoded)
        if (str(evidence.merchant_id), str(evidence.transaction_id)) != (
            row["merchant_id"],
            row["transaction_id"],
        ):
            raise RuntimeError("Stored provider read identity differs")
    return ReadAttempt(
        row["id"],
        identifier(row["merchant_id"]),
        identifier(row["transaction_id"]),
        row["generation"],
        Code(row["code"]),
        row["order_id"],
        evidence,
        from_timestamp(row["observed_at"]),
    )


async def record(
    connection: aiosqlite.Connection,
    selected: Claim,
    code: Code,
    now: datetime,
    *,
    order_id: str | None = None,
    evidence: CorrelatedTransaction | None = None,
) -> ReadAttempt:
    encoded = CorrelatedTransaction.model_validate(evidence).model_dump_json() if evidence else None
    fingerprint = hashlib.sha256(encoded.encode()).hexdigest() if encoded is not None else None
    async with connection.execute(
        "INSERT INTO platega_reconciliation_reads(id,merchant_id,transaction_id,generation,"
        "code,order_id,evidence_json,evidence_hash,observed_at) "
        "VALUES(?,?,?,?,?,?,?,?,?) RETURNING *",
        (
            selected.token,
            str(selected.merchant_id),
            str(selected.transaction_id),
            selected.generation,
            code.value,
            order_id,
            encoded,
            fingerprint,
            to_timestamp(now),
        ),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise RuntimeError("Provider read disappeared inside its transaction")
    return decode(row)


async def latest(
    connection: aiosqlite.Connection, merchant_id: UUID, transaction_id: UUID
) -> ReadAttempt | None:
    async with connection.execute(
        "SELECT * FROM platega_reconciliation_reads WHERE merchant_id=? AND transaction_id=? "
        "ORDER BY sequence DESC LIMIT 1",
        (str(identifier(merchant_id)), str(identifier(transaction_id))),
    ) as cursor:
        row = await cursor.fetchone()
    return decode(row) if row is not None else None
