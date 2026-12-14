"""Record callback provenance and schedule work atomically in caller-owned transactions."""

from datetime import datetime
from uuid import UUID

import aiosqlite

from sui_bot.identifiers import positive
from sui_bot.integrations.platega.callbacks import CallbackKind, CallbackNotice
from sui_bot.integrations.platega.models import identifier
from sui_bot.payments.inbox import codec
from sui_bot.payments.inbox.models import (
    CallbackAcceptance,
    CallbackConflict,
    CallbackEvent,
    ReconciliationSignal,
)
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


async def record(
    connection: aiosqlite.Connection, notice: CallbackNotice, now: datetime
) -> CallbackAcceptance:
    notice = CallbackNotice.model_validate(notice)
    encoded, fingerprint = codec.encode(notice)
    async with connection.execute(
        "SELECT * FROM platega_callback_events WHERE merchant_id=? AND event_hash=?",
        (str(notice.merchant_id), fingerprint),
    ) as cursor:
        previous = await cursor.fetchone()
    duplicate = previous is not None
    if previous is not None:
        event = codec.decode(previous)
        if event.notice != notice:
            raise CallbackConflict()
    else:
        async with connection.execute(
            "INSERT INTO platega_callback_events(merchant_id,subject_id,kind,event_json,event_hash,"
            "received_at) VALUES(?,?,?,?,?,?) RETURNING *",
            (
                str(notice.merchant_id),
                str(notice.subject_id),
                notice.kind.value,
                encoded,
                fingerprint,
                to_timestamp(now),
            ),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            raise RuntimeError("The callback event disappeared inside its transaction")
        event = codec.decode(row)
    if notice.kind == CallbackKind.TRANSACTION:
        await connection.execute(
            "INSERT INTO platega_reconciliation_signals(merchant_id,transaction_id,"
            "requested_generation,requested_at,latest_event_id) VALUES(?,?,1,?,?) "
            "ON CONFLICT(merchant_id,transaction_id) DO UPDATE SET "
            "requested_generation=requested_generation+1,"
            "requested_at=MAX(requested_at,excluded.requested_at),"
            "latest_event_id=excluded.latest_event_id",
            (str(notice.merchant_id), str(notice.subject_id), to_timestamp(now), event.id),
        )
    return CallbackAcceptance(event, duplicate)


def signal(row: aiosqlite.Row) -> ReconciliationSignal:
    return ReconciliationSignal(
        identifier(row["merchant_id"]),
        identifier(row["transaction_id"]),
        row["requested_generation"],
        row["completed_generation"],
        from_timestamp(row["requested_at"]),
        row["latest_event_id"],
    )


async def pending(
    connection: aiosqlite.Connection, merchant_id: UUID, limit: int
) -> tuple[ReconciliationSignal, ...]:
    merchant = identifier(merchant_id)
    positive(limit)
    if limit > 100:
        raise ValueError("Reconciliation batch limit exceeds 100")
    async with connection.execute(
        "SELECT * FROM platega_reconciliation_signals "
        "WHERE merchant_id=? AND completed_generation<requested_generation "
        "ORDER BY requested_at,merchant_id,transaction_id LIMIT ?",
        (str(merchant), limit),
    ) as cursor:
        return tuple(signal(row) for row in await cursor.fetchall())


async def complete(connection: aiosqlite.Connection, selected: ReconciliationSignal) -> None:
    merchant, transaction = identifier(selected.merchant_id), identifier(selected.transaction_id)
    positive(selected.requested_generation)
    cursor = await connection.execute(
        "UPDATE platega_reconciliation_signals "
        "SET completed_generation=MAX(completed_generation,?) "
        "WHERE merchant_id=? AND transaction_id=? AND requested_generation>=?",
        (
            selected.requested_generation,
            str(merchant),
            str(transaction),
            selected.requested_generation,
        ),
    )
    async with cursor:
        if cursor.rowcount != 1:
            raise CallbackConflict()


async def event(
    connection: aiosqlite.Connection, merchant_id: UUID, event_id: int
) -> CallbackEvent:
    merchant = identifier(merchant_id)
    positive(event_id)
    async with connection.execute(
        "SELECT * FROM platega_callback_events WHERE id=? AND merchant_id=?",
        (event_id, str(merchant)),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise CallbackConflict()
    return codec.decode(row)
