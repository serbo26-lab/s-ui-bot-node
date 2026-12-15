"""Append correlated native facts; never reinterpret an old attempt's decision."""

import hashlib
import json
from datetime import datetime

import aiosqlite
from pydantic import ValidationError

from sui_bot.applications.models import PreparedApplication
from sui_bot.integrations.panel.command_receipts import verify_command_result
from sui_bot.integrations.panel.command_results import CommandResult
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import to_timestamp


def encoded(result: CommandResult) -> tuple[str, str]:
    value = json.dumps(result.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return value, hashlib.sha256(value.encode()).hexdigest()


def decode(row: aiosqlite.Row, prepared: PreparedApplication) -> CommandResult:
    try:
        value = CommandResult.model_validate_json(row["result_json"])
        if encoded(value) != (row["result_json"], row["result_hash"]):
            raise StoredDataError("Stored native decision integrity differs")
        return verify(prepared, value)
    except ValidationError, PanelError:
        raise StoredDataError("Stored native decision differs from its durable request") from None


def verify(prepared: PreparedApplication, result: CommandResult) -> CommandResult:
    value = CommandResult.model_validate(result)
    verify_command_result(prepared.request, value)
    if value.attempt.sequence != 1:
        raise PanelError("command_receipt_mismatch")
    return value


async def latest(
    connection: aiosqlite.Connection, prepared: PreparedApplication
) -> aiosqlite.Row | None:
    async with connection.execute(
        "SELECT * FROM paid_application_decisions WHERE attempt_id=? ORDER BY id DESC LIMIT 1",
        (prepared.request.execution.attempt_id,),
    ) as cursor:
        row = await cursor.fetchone()
    if row is not None:
        decode(row, prepared)
    return row


def consistent(previous: CommandResult, result: CommandResult) -> None:
    # Propagation changes independently. The selected decision and an existing
    # commitment never change, even if a stale transport reply arrives later.
    if (
        previous.attempt != result.attempt
        or (previous.effect is not None and previous.effect != result.effect)
        or (previous.operation_state == "committed" and result.operation_state != "committed")
    ):
        raise PanelError("command_receipt_conflict")


async def append(
    connection: aiosqlite.Connection,
    prepared: PreparedApplication,
    result: CommandResult,
    now: datetime,
) -> aiosqlite.Row:
    value = verify(prepared, result)
    previous = await latest(connection, prepared)
    if previous is not None:
        consistent(decode(previous, prepared), value)
    body, fingerprint = encoded(value)
    async with connection.execute(
        "SELECT * FROM paid_application_decisions WHERE attempt_id=? AND result_hash=?",
        (prepared.request.execution.attempt_id, fingerprint),
    ) as cursor:
        replay = await cursor.fetchone()
    if replay is not None:
        decode(replay, prepared)
        return replay
    async with connection.execute(
        "INSERT INTO paid_application_decisions(attempt_id,result_json,result_hash,observed_at) "
        "VALUES(?,?,?,?) RETURNING *",
        (prepared.request.execution.attempt_id, body, fingerprint, to_timestamp(now)),
    ) as cursor:
        saved = await cursor.fetchone()
    if saved is None:
        raise StoredDataError("Native decision disappeared inside its transaction")
    return saved
