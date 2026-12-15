"""Map a checked paid order to native terms without reloading a mutable catalog.

These pure builders grant no authorization or money proof. Their caller must
read the actual order, verified receipt and obligation in one local transaction,
and persist the exact intention/attempt before invoking the panel adapter.
"""

from typing import Literal

from sui_bot.applications.models import (
    ApplicationReviewRequired,
    ApplicationUnsupported,
    ReviewCode,
)
from sui_bot.integrations.panel.command_requests import (
    Command,
    CommandRequest,
    ExecutionAttempt,
    RenewalTerms,
)
from sui_bot.integrations.panel.command_results import EntitlementContext
from sui_bot.orders.models import Order, OrderKind
from sui_bot.payments.obligations.models import PaidObligation
from sui_bot.storage.errors import StoredDataError


def paid_renewal_command(order: Order, obligation: PaidObligation) -> Command:
    if obligation.order_id != order.id or obligation.operation_id != order.id:
        raise StoredDataError("Paid application identity differs from its order")
    snapshot = order.snapshot
    if snapshot.kind != OrderKind.RENEW:
        raise ApplicationUnsupported()
    if snapshot.subscription_id is None or snapshot.subscription_revision is None:
        raise StoredDataError("Paid renewal has no original subscription basis")
    terms = snapshot.terms
    action: Literal["unlimited", "restart_cycle", "add_quota"] = (
        "unlimited"
        if terms.quota_bytes is None
        else "restart_cycle"
        if terms.auto_reset
        else "add_quota"
    )
    return Command(
        contract_version="1",
        panel_id=snapshot.panel_id,
        operation_id=obligation.operation_id,
        order_ref=order.id,
        customer_ref=order.customer_ref,
        subscription_id=snapshot.subscription_id,
        access_profile_id=snapshot.profile_id,
        kind="renew",
        renew=RenewalTerms(
            days=terms.days,
            quota_bytes=terms.quota_bytes,
            auto_reset=terms.auto_reset,
            reset_days=terms.reset_days,
            traffic_action=action,
        ),
    )


def initial_renewal_request(
    order: Order,
    obligation: PaidObligation,
    context: EntitlementContext,
    *,
    attempt_id: str,
) -> CommandRequest:
    context = EntitlementContext.model_validate(context)
    command = paid_renewal_command(order, obligation)
    if (
        context.customer_ref != order.customer_ref
        or context.subscription_id != command.subscription_id
    ):
        raise ApplicationReviewRequired(ReviewCode.OWNER)
    if context.kind != "paid":
        raise ApplicationReviewRequired(ReviewCode.KIND)
    if (
        context.access_profile_id != command.access_profile_id
        or context.profile_revision != order.snapshot.profile_revision
    ):
        raise ApplicationReviewRequired(ReviewCode.PROFILE)
    if context.access.revision != order.snapshot.subscription_revision:
        raise ApplicationReviewRequired(ReviewCode.REVISION)
    return CommandRequest(
        command=command,
        execution=ExecutionAttempt(
            attempt_id=attempt_id,
            expected_revision=context.access.revision,
            profile_revision=context.profile_revision,
        ),
    )
