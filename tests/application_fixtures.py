"""Synthetic native decisions for the persisted paid application boundary."""

from sui_bot.integrations.panel.command_results import CommandResult
from tests.test_orders import NOW


def native_result(prepared, context, *, rejected=False, now=NOW):
    before = context.access
    after = before.model_copy(update={"revision": before.revision + 1, "expiry": 1_900_000_000})
    request = prepared.request
    command = request.command
    return CommandResult(
        contract_version="1",
        panel_id=command.panel_id,
        operation_id=command.operation_id,
        order_ref=command.order_ref,
        customer_ref=command.customer_ref,
        subscription_id=command.subscription_id,
        kind=command.kind,
        command_hash=command.digest(),
        operation_state="rejected" if rejected else "committed",
        attempt={
            "attempt_id": request.execution.attempt_id,
            "request_hash": request.digest(),
            "sequence": 1,
            "state": "rejected" if rejected else "committed",
            "code": "revision_conflict" if rejected else "",
            "before_revision": before.revision,
            "after_revision": None if rejected else after.revision,
            "created_at": now,
        },
        effect=None
        if rejected
        else {
            "before": before,
            "after": after,
            "committed_at": now,
            "traffic_action": command.renew.traffic_action,
        },
        propagation={
            "local_state": "not_requested" if rejected else "pending",
            "remote_state": "not_requested" if rejected else "pending",
            "current_revision": before.revision if rejected else after.revision,
            "last_code": "",
        },
    )


async def total(value, table):
    assert table in {
        "paid_application_decisions",
        "paid_application_commits",
        "paid_application_settlements",
        "paid_order_obligations",
        "payment_receipts",
        "commercial_order_holds",
    }
    async with (
        value.orders.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM " + table) as cursor,
    ):
        return (await cursor.fetchone())[0]
