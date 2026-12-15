"""Persisted canonical requests are checked against the actual immutable order."""

import aiosqlite
from pydantic import ValidationError

from sui_bot.applications.intent import paid_renewal_command
from sui_bot.applications.models import PreparedApplication
from sui_bot.integrations.panel.command_requests import Command, CommandRequest
from sui_bot.orders.codec import encode
from sui_bot.orders.models import Order
from sui_bot.payments.obligations.models import PaidObligation
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import from_timestamp


def decode(row: aiosqlite.Row, order: Order, obligation: PaidObligation) -> PreparedApplication:
    try:
        command = Command.model_validate_json(row["command_json"])
        request = CommandRequest.model_validate_json(row["request_json"])
        expected = paid_renewal_command(order, obligation)
        if not intent_matches(row, order, command, expected) or not attempt_matches(
            row, order, command, request
        ):
            raise StoredDataError("Stored application differs from its original purchased proof")
        return PreparedApplication(
            order.id, row["snapshot_hash"], request, from_timestamp(row["created_at"])
        )
    except ValidationError:
        raise StoredDataError("Stored application request is invalid") from None


def intent_matches(row: aiosqlite.Row, order: Order, command: Command, expected: Command) -> bool:
    return (
        row["order_id"],
        row["customer_ref"],
        row["snapshot_hash"],
        row["command_json"],
        row["command_hash"],
        command.digest(),
    ) == (
        order.id,
        order.customer_ref,
        encode(order.snapshot)[1],
        command.canonical_bytes().decode(),
        command.digest(),
        expected.digest(),
    )


def attempt_matches(
    row: aiosqlite.Row, order: Order, command: Command, request: CommandRequest
) -> bool:
    return (
        request.command,
        row["request_json"],
        row["request_hash"],
        row["attempt_id"],
        request.execution.expected_revision,
        row["expected_revision"],
        request.execution.profile_revision,
        row["profile_revision"],
        request.execution.previous_attempt_id,
        row["attempt_created_at"],
    ) == (
        command,
        request.canonical_bytes().decode(),
        request.digest(),
        request.execution.attempt_id,
        order.snapshot.subscription_revision,
        order.snapshot.subscription_revision,
        order.snapshot.profile_revision,
        order.snapshot.profile_revision,
        None,
        row["created_at"],
    )
