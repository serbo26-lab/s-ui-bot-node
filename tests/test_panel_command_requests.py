"""Exact business/attempt separation and synthetic native wire compatibility."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.support.rejected_panel.command_requests import CommandRequest, ControlTerms

NATIVE_VECTORS = json.loads(
    (Path(__file__).parent / "fixtures/panel/commands-v1.json").read_text(encoding="utf-8")
)["vectors"]


@pytest.fixture
def command_request_data() -> dict:
    return {
        "command": {
            "contract_version": "1",
            "panel_id": "panel-example",
            "operation_id": "operation-example",
            "order_ref": "order-example",
            "customer_ref": "customer-example",
            "subscription_id": "subscription-example",
            "access_profile_id": "profile-example",
            "kind": "renew",
            "renew": {
                "days": 30,
                "quota_bytes": None,
                "auto_reset": False,
                "reset_days": None,
                "traffic_action": "unlimited",
            },
        },
        "execution": {
            "attempt_id": "attempt-example",
            "expected_revision": 7,
            "profile_revision": 4,
        },
    }


def test_native_wire_omits_only_explicit_optional_fields(command_request_data):
    value = CommandRequest.model_validate(command_request_data)
    wire = json.loads(value.canonical_bytes())
    assert wire == command_request_data
    assert wire["command"]["renew"]["quota_bytes"] is None
    assert wire["command"]["renew"]["reset_days"] is None
    assert value.digest() == hashlib.sha256(value.canonical_bytes()).hexdigest()
    assert value.command.digest() != value.digest()


@pytest.mark.parametrize("vector", NATIVE_VECTORS, ids=lambda item: item["name"])
def test_native_coordinator_bytes_and_hashes_match_exactly(vector):
    value = CommandRequest.model_validate(vector["input"])
    native = vector["native"]
    assert value.command.canonical_bytes().decode("utf-8") == native["command_bytes"]
    assert value.command.digest() == native["command_hash"]
    assert value.canonical_bytes().decode("utf-8") == native["request_bytes"]
    assert value.digest() == native["request_hash"]


def test_reviewed_retry_changes_execution_hash_but_preserves_the_paid_intention(
    command_request_data,
):
    original = CommandRequest.model_validate(command_request_data)
    reviewed = deepcopy(command_request_data)
    reviewed["execution"].update(
        attempt_id="reviewed-attempt", previous_attempt_id="attempt-example", expected_revision=9
    )
    retried = CommandRequest.model_validate(reviewed)
    assert original.command.canonical_bytes() == retried.command.canonical_bytes()
    assert original.command.digest() == retried.command.digest()
    assert original.digest() != retried.digest()


@pytest.mark.parametrize("value", [True, 1.5, "30", 0, -1, 2**63])
def test_native_terms_use_exact_bounded_signed_integers(command_request_data, value):
    command_request_data["command"]["renew"]["days"] = value
    with pytest.raises(ValidationError):
        CommandRequest.model_validate(command_request_data)


@pytest.mark.parametrize("action", ["add_quota", "restart_cycle"])
def test_unlimited_quota_does_not_guess_another_traffic_action(command_request_data, action):
    command_request_data["command"]["renew"]["traffic_action"] = action
    with pytest.raises(ValidationError):
        CommandRequest.model_validate(command_request_data)


def test_renewal_fence_is_distinct_from_control_review(command_request_data):
    command_request_data["execution"]["profile_revision"] = None
    with pytest.raises(ValidationError):
        CommandRequest.model_validate(command_request_data)
    command_request_data["command"].pop("renew")
    command_request_data["command"].pop("order_ref")
    command_request_data["command"].update(
        kind="access_control",
        access_control={
            "blocked": True,
            "blocked_until": None,
            "reason": "antiabuse",
            "restore_enabled": False,
        },
    )
    value = CommandRequest.model_validate(command_request_data)
    assert "order_ref" not in value.command.wire()
    assert "renew" not in value.command.wire()
    assert json.loads(value.canonical_bytes())["execution"]["profile_revision"] is None


def test_self_referencing_attempt_and_unknown_arguments_are_rejected(command_request_data):
    command_request_data["execution"]["previous_attempt_id"] = "attempt-example"
    with pytest.raises(ValidationError):
        CommandRequest.model_validate(command_request_data)
    command_request_data["execution"].pop("previous_attempt_id")
    command_request_data["command"]["renew"]["silent_reset"] = True
    with pytest.raises(ValidationError):
        CommandRequest.model_validate(command_request_data)


def test_reset_interval_and_business_order_policy_are_mandatory(command_request_data):
    invalid_reset = deepcopy(command_request_data)
    invalid_reset["command"]["renew"]["auto_reset"] = True
    with pytest.raises(ValidationError):
        CommandRequest.model_validate(invalid_reset)
    command_request_data["command"].pop("order_ref")
    with pytest.raises(ValidationError):
        CommandRequest.model_validate(command_request_data)


@pytest.mark.parametrize(
    "blocked,until,reason,restore",
    [
        (True, None, "", False),
        (True, None, "operator", True),
        (True, 0, "antiabuse", False),
        (False, None, "account", False),
        (False, 1_800_000_000, "", False),
    ],
)
def test_control_review_cannot_silently_clear_or_bypass_a_restriction(
    blocked, until, reason, restore
):
    with pytest.raises(ValidationError):
        ControlTerms(blocked=blocked, blocked_until=until, reason=reason, restore_enabled=restore)
