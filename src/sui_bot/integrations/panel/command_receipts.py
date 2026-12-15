"""Bind a native decision to the exact persisted intention and execution fence."""

from sui_bot.integrations.panel.command_requests import CommandRequest
from sui_bot.integrations.panel.command_results import CommandResult
from sui_bot.integrations.panel.errors import PanelError


def verify_command_result(request: CommandRequest, result: CommandResult) -> CommandResult:
    command = request.command
    expected = (
        command.contract_version,
        command.panel_id,
        command.operation_id,
        command.order_ref,
        command.customer_ref,
        command.subscription_id,
        command.kind,
        command.digest(),
        request.execution.attempt_id,
        request.digest(),
    )
    actual = (
        result.contract_version,
        result.panel_id,
        result.operation_id,
        result.order_ref,
        result.customer_ref,
        result.subscription_id,
        result.kind,
        result.command_hash,
        result.attempt.attempt_id,
        result.attempt.request_hash,
    )
    if actual != expected:
        raise PanelError("command_receipt_mismatch")
    if (
        result.attempt.state == "committed"
        and result.attempt.before_revision != request.execution.expected_revision
    ):
        raise PanelError("command_receipt_mismatch")
    expected_action = command.renew.traffic_action if command.renew is not None else "preserve"
    if result.effect is not None and result.effect.traffic_action != expected_action:
        raise PanelError("command_receipt_mismatch")
    # Native quota, reset and access calculations belong to the panel. The bot
    # verifies identity, exact terms and fencing rather than building a second
    # entitlement engine. A committed result can still await physical delivery.
    return result
