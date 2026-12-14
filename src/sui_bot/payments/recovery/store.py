"""Frozen-attempt lookup and immutable recovery facts inside caller-owned transactions."""

import hashlib
from datetime import datetime
from uuid import UUID

import aiosqlite

from sui_bot.integrations.platega.models import CorrelatedTransaction, ExpectedPayment
from sui_bot.payments import store as payments
from sui_bot.payments.issuance import store as issuance
from sui_bot.payments.issuance.models import CreationPhase
from sui_bot.payments.models import PaymentReferenceConflict
from sui_bot.payments.recovery.models import RecoveryObservation, RecoveryUnavailable
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


async def expected(
    connection: aiosqlite.Connection,
    order_id: str,
    customer_ref: str,
    transaction_id: UUID,
) -> ExpectedPayment:
    intent = await issuance.load(connection, order_id, customer_ref)
    if intent is None or intent.phase == CreationPhase.PREPARED:
        raise RecoveryUnavailable()
    if intent.invoice is not None and intent.invoice.transaction_id != transaction_id:
        raise PaymentReferenceConflict()
    value = ExpectedPayment(
        transaction_id=transaction_id,
        merchant_id=intent.request.merchant_id,
        payload=intent.request.payload,
        amount_minor=intent.request.amount_minor,
    )
    reference = await payments.reference(connection, order_id, customer_ref)
    if reference is not None and reference.expected != value:
        raise PaymentReferenceConflict()
    return value


def decode(row: aiosqlite.Row) -> RecoveryObservation:
    encoded = row["evidence_json"]
    if hashlib.sha256(encoded.encode()).hexdigest() != row["evidence_hash"]:
        raise RuntimeError("Stored recovery observation integrity differs")
    evidence = CorrelatedTransaction.model_validate_json(encoded)
    if str(evidence.transaction_id) != row["transaction_id"]:
        raise RuntimeError("Stored recovery observation transaction differs")
    return RecoveryObservation(
        row["id"], row["order_id"], evidence, row["actor_id"], from_timestamp(row["observed_at"])
    )


async def append(
    connection: aiosqlite.Connection,
    order_id: str,
    evidence: CorrelatedTransaction,
    actor_id: int,
    now: datetime,
) -> RecoveryObservation:
    value = CorrelatedTransaction.model_validate(evidence)
    encoded = value.model_dump_json()
    fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
    async with connection.execute(
        "SELECT * FROM payment_recovery_observations WHERE order_id=? AND evidence_hash=?",
        (order_id, fingerprint),
    ) as cursor:
        previous = await cursor.fetchone()
    if previous is not None:
        saved = decode(previous)
        if saved.evidence != value:
            raise PaymentReferenceConflict()
        return saved
    cursor = await connection.execute(
        "INSERT INTO payment_recovery_observations(order_id,transaction_id,evidence_json,"
        "evidence_hash,actor_id,observed_at) VALUES(?,?,?,?,?,?) RETURNING *",
        (order_id, str(value.transaction_id), encoded, fingerprint, actor_id, to_timestamp(now)),
    )
    async with cursor:
        row = await cursor.fetchone()
    if row is None:
        raise RuntimeError("The recovery observation disappeared inside its transaction")
    return decode(row)
