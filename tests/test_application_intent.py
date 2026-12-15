"""Frozen purchased terms cannot be repriced or silently rebased during fulfilment."""

from dataclasses import replace

import pytest

from sui_bot.applications.intent import initial_renewal_request, paid_renewal_command
from sui_bot.applications.models import (
    ApplicationReviewRequired,
    ApplicationUnsupported,
    ReviewCode,
)
from sui_bot.catalog.models import PeriodTerms
from sui_bot.integrations.panel.command_results import EntitlementContext
from sui_bot.orders.codec import encode
from sui_bot.orders.models import Order, OrderKind
from sui_bot.payments.obligations.models import PaidObligation
from sui_bot.storage.errors import StoredDataError
from tests.test_orders import NOW, snapshot


@pytest.fixture
def application_intent():
    purchased = snapshot(OrderKind.RENEW)
    order = Order("a" * 32, "customer-one", "b" * 32, purchased, NOW)
    obligation = PaidObligation(order.id, order.id, NOW)
    context = EntitlementContext(
        customer_ref=order.customer_ref,
        subscription_id=purchased.subscription_id,
        access_profile_id=purchased.profile_id,
        profile_revision=purchased.profile_revision,
        kind="paid",
        access={
            "revision": purchased.subscription_revision,
            "enabled": False,
            "expiry": 0,
            "volume": 100,
            "auto_reset": False,
            "reset_days": 0,
            "next_reset": 0,
            "control_known": False,
            "restricted": False,
            "activation_due": False,
        },
    )
    return order, obligation, context


@pytest.mark.parametrize("mode", ["unlimited", "add_quota", "restart_cycle"])
def test_native_command_retains_original_period_quota_identity_and_snapshot(
    application_intent, mode
):
    order, obligation, context = application_intent
    terms = PeriodTerms(
        days=45,
        price_minor=order.snapshot.terms.price_minor,
        quota_bytes=None if mode == "unlimited" else 100,
        auto_reset=mode == "restart_cycle",
        reset_days=7 if mode == "restart_cycle" else None,
    )
    order = replace(order, snapshot=order.snapshot.model_copy(update={"terms": terms}))
    original = encode(order.snapshot)
    request = initial_renewal_request(order, obligation, context, attempt_id="attempt-one")
    assert request.command.operation_id == order.id == request.command.order_ref
    assert request.command.renew.days == 45
    assert request.command.renew.quota_bytes == terms.quota_bytes
    assert request.command.renew.traffic_action == mode
    assert request.execution.expected_revision == order.snapshot.subscription_revision
    assert encode(order.snapshot) == original
    assert order.snapshot.schema_version == 1


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("customer_ref", "customer-other", ReviewCode.OWNER),
        ("subscription_id", "subscription-other", ReviewCode.OWNER),
        ("kind", "trial", ReviewCode.KIND),
        ("access_profile_id", "group-other", ReviewCode.PROFILE),
        ("profile_revision", 99, ReviewCode.PROFILE),
    ],
)
def test_changed_owner_kind_or_profile_requires_review(application_intent, field, value, code):
    order, obligation, context = application_intent
    changed = context.model_copy(update={field: value})
    with pytest.raises(ApplicationReviewRequired) as caught:
        initial_renewal_request(order, obligation, changed, attempt_id="attempt-one")
    assert caught.value.code == code


def test_fresh_revision_is_not_permission_to_override_the_quote(application_intent):
    order, obligation, context = application_intent
    changed = context.model_copy(
        update={"access": context.access.model_copy(update={"revision": 99})}
    )
    with pytest.raises(ApplicationReviewRequired) as caught:
        initial_renewal_request(order, obligation, changed, attempt_id="attempt-one")
    assert caught.value.code == ReviewCode.REVISION


def test_unknown_review_stays_in_native_authority_instead_of_granting_enable(application_intent):
    order, obligation, context = application_intent
    request = initial_renewal_request(order, obligation, context, attempt_id="attempt-one")
    assert not context.access.control_known
    assert "enable" not in request.command.wire()
    assert "access_control" not in request.command.wire()


def test_another_obligation_cannot_borrow_the_orders_native_operation(application_intent):
    order, obligation, _ = application_intent
    for changed in (
        replace(obligation, order_id="other-order"),
        replace(obligation, operation_id="other-operation"),
    ):
        with pytest.raises(StoredDataError):
            paid_renewal_command(order, changed)


def test_unsupported_purchase_never_falls_back_to_empty_native_access(application_intent):
    order, obligation, _ = application_intent
    changed = replace(order, snapshot=snapshot(OrderKind.PURCHASE))
    with pytest.raises(ApplicationUnsupported):
        paid_renewal_command(changed, obligation)
