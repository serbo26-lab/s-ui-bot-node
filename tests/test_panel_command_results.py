"""A durable financial decision never masquerades as completed VPN delivery."""

from copy import deepcopy

import pytest
from pydantic import ValidationError

from tests.support.rejected_panel.command_results import CommandResult, EntitlementContext


@pytest.fixture
def command_result_data() -> dict:
    before = {
        "revision": 7,
        "enabled": False,
        "expiry": 1_800_000_000,
        "volume": 100,
        "auto_reset": False,
        "reset_days": 0,
        "next_reset": 0,
        "control_known": True,
        "restricted": False,
        "activation_due": False,
    }
    after = {**before, "revision": 8, "enabled": True, "expiry": 1_802_592_000}
    return {
        "contract_version": "1",
        "panel_id": "panel-example",
        "operation_id": "operation-example",
        "order_ref": "order-example",
        "customer_ref": "customer-example",
        "subscription_id": "subscription-example",
        "kind": "renew",
        "command_hash": "a" * 64,
        "operation_state": "committed",
        "attempt": {
            "attempt_id": "attempt-example",
            "request_hash": "b" * 64,
            "sequence": 1,
            "state": "committed",
            "code": "",
            "before_revision": 7,
            "after_revision": 8,
            "created_at": "2026-01-01T00:00:00Z",
        },
        "effect": {
            "before": before,
            "after": after,
            "committed_at": "2026-01-01T00:00:00Z",
            "traffic_action": "add_quota",
        },
        "propagation": {
            "local_state": "pending",
            "remote_state": "pending",
            "current_revision": 8,
            "last_code": "local_access_delivery_failed",
        },
    }


def test_committed_result_is_distinct_from_failed_physical_delivery(command_result_data):
    value = CommandResult.model_validate(command_result_data)
    assert value.operation_state == "committed"
    assert value.attempt.state == "committed"
    assert value.propagation.local_state == "pending"
    assert value.effect.after.enabled


def test_old_rejection_remains_a_rejection_after_a_later_attempt_commits(command_result_data):
    command_result_data["attempt"].update(
        state="rejected", code="revision_conflict", before_revision=6, after_revision=None
    )
    value = CommandResult.model_validate(command_result_data)
    assert value.operation_state == "committed"
    assert value.attempt.state == "rejected"
    assert value.effect is not None


@pytest.mark.parametrize("field,value", [("code", "revision_conflict"), ("after_revision", None)])
def test_committed_attempt_cannot_have_a_rejection_or_missing_revision(
    command_result_data, field, value
):
    command_result_data["attempt"][field] = value
    with pytest.raises(ValidationError):
        CommandResult.model_validate(command_result_data)


@pytest.mark.parametrize("field,value", [("before_revision", 5), ("after_revision", 9)])
def test_selected_committed_attempt_must_match_the_effect(command_result_data, field, value):
    command_result_data["attempt"][field] = value
    with pytest.raises(ValidationError):
        CommandResult.model_validate(command_result_data)


def test_committed_attempt_must_match_the_effect_timestamp(command_result_data):
    command_result_data["effect"]["committed_at"] = "2026-01-01T00:00:01Z"
    with pytest.raises(ValidationError):
        CommandResult.model_validate(command_result_data)


def test_a_rejected_operation_has_no_grant_or_propagation(command_result_data):
    command_result_data.update(operation_state="rejected", effect=None)
    command_result_data["attempt"].update(
        state="rejected", code="revision_conflict", after_revision=None
    )
    with pytest.raises(ValidationError):
        CommandResult.model_validate(command_result_data)
    command_result_data["propagation"].update(
        local_state="not_requested", remote_state="not_requested", last_code=""
    )
    assert CommandResult.model_validate(command_result_data).effect is None


@pytest.mark.parametrize("value", [None, -1, True, 2**63])
def test_native_unknown_quota_is_not_unlimited_zero(command_result_data, value):
    command_result_data["effect"]["after"]["volume"] = value
    with pytest.raises(ValidationError):
        CommandResult.model_validate(command_result_data)


def test_restriction_state_requires_review_and_disabled_access(command_result_data):
    command_result_data["effect"]["after"].update(restricted=True, enabled=False)
    assert CommandResult.model_validate(command_result_data).effect.after.restricted
    command_result_data["effect"]["after"]["control_known"] = False
    with pytest.raises(ValidationError):
        CommandResult.model_validate(command_result_data)


def test_unreviewed_disabled_access_remains_explicitly_unknown(command_result_data):
    context = {
        "customer_ref": "customer-example",
        "subscription_id": "subscription-example",
        "access_profile_id": "profile-example",
        "profile_revision": 4,
        "kind": "paid",
        "access": deepcopy(command_result_data["effect"]["before"]),
    }
    context["access"].update(control_known=False, activation_due=True)
    value = EntitlementContext.model_validate(context)
    assert not value.access.control_known
    assert value.access.activation_due


def test_native_revision_and_committed_effect_cannot_rewind(command_result_data):
    stale = deepcopy(command_result_data)
    stale["propagation"]["current_revision"] = 6
    with pytest.raises(ValidationError):
        CommandResult.model_validate(stale)
    command_result_data["effect"]["after"]["revision"] = 6
    with pytest.raises(ValidationError):
        CommandResult.model_validate(command_result_data)


def test_operation_effect_order_and_rejection_are_explicit(command_result_data):
    missing_order = deepcopy(command_result_data)
    missing_order["order_ref"] = None
    with pytest.raises(ValidationError):
        CommandResult.model_validate(missing_order)
    no_effect = deepcopy(command_result_data)
    no_effect["effect"] = None
    with pytest.raises(ValidationError):
        CommandResult.model_validate(no_effect)
    command_result_data["attempt"].update(state="rejected", after_revision=None)
    with pytest.raises(ValidationError):
        CommandResult.model_validate(command_result_data)
