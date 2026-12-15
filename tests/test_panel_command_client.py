"""One-send command transport, exact recovery and redacted uncertain outcomes."""

import json
from copy import deepcopy

import httpx
import pytest
from pydantic import ValidationError

from sui_bot.integrations.panel.client import MAX_RESPONSE_BYTES, PanelClient
from sui_bot.integrations.panel.command_requests import CommandRequest
from sui_bot.integrations.panel.errors import PanelCommandOutcomeUnknown, PanelError
from tests.test_panel_client import fixture as fixture
from tests.test_panel_client import settings as settings
from tests.test_panel_command_requests import command_request_data as command_request_data
from tests.test_panel_command_results import command_result_data as command_result_data


def matching_command(command_request_data, command_result_data):
    data = deepcopy(command_request_data)
    data["command"]["panel_id"] = "panel-lab"
    request = CommandRequest.model_validate(data)
    result = deepcopy(command_result_data)
    result.update(panel_id="panel-lab", command_hash=request.command.digest())
    result["attempt"]["request_hash"] = request.digest()
    result["effect"]["traffic_action"] = request.command.renew.traffic_action
    return request, result


def command_capabilities(fixture):
    return {**fixture["capabilities"], "commands": ["renew", "access_control"]}


async def test_exact_native_write_and_recovery_share_the_bounded_http_adapter(
    settings, fixture, command_request_data, command_result_data
):
    request, result = matching_command(command_request_data, command_result_data)
    calls = []

    def handle(message):
        calls.append(message)
        if message.url.path.endswith("/capabilities"):
            return httpx.Response(200, json=command_capabilities(fixture))
        if message.method == "POST":
            assert message.content == request.canonical_bytes()
            assert message.headers["Content-Type"] == "application/json"
        else:
            assert message.url.params["customer_ref"] == "customer-example"
            assert message.url.params["attempt_id"] == "attempt-example"
        assert message.headers["Token"] == "synthetic-integration-token"
        return httpx.Response(200, json=result)

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        original = await client.execute_command(request)
        recovered = await client.command_status(request)
    assert original == recovered
    assert original.operation_state == "committed"
    assert original.propagation.local_state == "pending"
    assert [message.method for message in calls] == ["GET", "POST", "GET", "GET"]


async def test_missing_command_permission_does_not_send_a_write(
    settings, fixture, command_request_data
):
    command_request_data["command"]["panel_id"] = "panel-lab"
    request = CommandRequest.model_validate(command_request_data)
    calls = []

    def handle(message):
        calls.append(message)
        return httpx.Response(200, json=fixture["capabilities"])

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelError, match="command_not_supported"):
            await client.execute_command(request)
    assert len(calls) == 1
    assert calls[0].method == "GET"


@pytest.mark.parametrize(
    "failure", ["timeout", "bad-json", "wrong-hash", "wrong-policy", "oversized", "untrusted-409"]
)
async def test_uncertain_reply_never_resends_or_fabricates_a_final_decision(
    settings, fixture, command_request_data, command_result_data, failure
):
    request, result = matching_command(command_request_data, command_result_data)
    sent = []

    def handle(message):
        if message.method == "GET":
            return httpx.Response(200, json=command_capabilities(fixture))
        sent.append(message)
        if failure == "timeout":
            raise httpx.ReadTimeout("synthetic-sensitive-diagnostic", request=message)
        if failure == "bad-json":
            return httpx.Response(200, text="synthetic-sensitive-diagnostic")
        if failure == "wrong-hash":
            result["attempt"]["request_hash"] = "0" * 64
            return httpx.Response(200, json=result)
        if failure == "wrong-policy":
            result["effect"]["traffic_action"] = "preserve"
            return httpx.Response(200, json=result)
        if failure == "oversized":
            return httpx.Response(200, content=b"x" * (MAX_RESPONSE_BYTES + 1))
        return httpx.Response(409, text="synthetic-sensitive-diagnostic")

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelCommandOutcomeUnknown) as caught:
            await client.execute_command(request)
    assert len(sent) == 1
    assert not caught.value.retryable
    assert "synthetic-sensitive-diagnostic" not in str(caught.value)
    assert "synthetic-integration-token" not in repr(caught.value)


@pytest.mark.parametrize(
    "field,value",
    [
        ("customer_ref", "customer-other"),
        ("subscription_id", "subscription-other"),
        ("operation_id", "operation-other"),
        ("order_ref", "order-other"),
    ],
)
async def test_recovery_rejects_another_owners_or_orders_receipt(
    settings, fixture, command_request_data, command_result_data, field, value
):
    request, result = matching_command(command_request_data, command_result_data)
    result[field] = value

    def handle(message):
        if message.url.path.endswith("/capabilities"):
            return httpx.Response(200, json=command_capabilities(fixture))
        return httpx.Response(200, json=result)

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelError, match="command_receipt_mismatch"):
            await client.command_status(request)


async def test_verified_rejection_is_not_mislabeled_as_unknown_payment_application(
    settings, fixture, command_request_data, command_result_data
):
    request, _ = matching_command(command_request_data, command_result_data)

    def handle(message):
        if message.method == "GET":
            return httpx.Response(200, json=command_capabilities(fixture))
        return httpx.Response(
            409, json={"error": {"code": "operation_conflict", "retryable": False}}
        )

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelError, match="operation_conflict") as caught:
            await client.execute_command(request)
    assert not isinstance(caught.value, PanelCommandOutcomeUnknown)


async def test_context_retains_the_exact_owner_and_unknown_review_state(
    settings, fixture, command_result_data
):
    context = {
        "customer_ref": "customer-example",
        "subscription_id": "subscription-example",
        "access_profile_id": "profile-example",
        "profile_revision": 4,
        "kind": "paid",
        "access": {**command_result_data["effect"]["before"], "control_known": False},
    }

    def handle(message):
        if message.url.path.endswith("/capabilities"):
            return httpx.Response(200, json=command_capabilities(fixture))
        assert message.url.params["customer_ref"] == "customer-example"
        return httpx.Response(200, json=context)

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        value = await client.entitlement_context("customer-example", "subscription-example")
        assert not value.access.control_known
        context["customer_ref"] = "customer-other"
        with pytest.raises(PanelError, match="owner_mismatch"):
            await client.entitlement_context("customer-example", "subscription-example")


def test_wire_remains_typed_json_without_native_credentials(command_request_data):
    request = CommandRequest.model_validate(command_request_data)
    data = json.loads(request.canonical_bytes())
    assert data["command"]["customer_ref"] == "customer-example"
    assert "native_client_id" not in data["command"]
    assert "links" not in data["command"]


@pytest.mark.parametrize("method", ["execute_command", "command_status"])
async def test_another_panel_intention_is_rejected_before_resource_transport(
    settings, fixture, command_request_data, method
):
    request = CommandRequest.model_validate(command_request_data)
    calls = []

    def handle(message):
        calls.append(message)
        return httpx.Response(200, json=command_capabilities(fixture))

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelError, match="panel_identity_mismatch"):
            await getattr(client, method)(request)
    assert len(calls) == 1
    assert calls[0].url.path.endswith("/capabilities")


async def test_a_committed_receipt_cannot_replace_the_execution_revision(
    settings, fixture, command_request_data, command_result_data
):
    request, result = matching_command(command_request_data, command_result_data)
    result["attempt"]["before_revision"] = 6
    result["effect"]["before"]["revision"] = 6

    def handle(message):
        if message.url.path.endswith("/capabilities"):
            return httpx.Response(200, json=command_capabilities(fixture))
        return httpx.Response(200, json=result)

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelCommandOutcomeUnknown):
            await client.execute_command(request)


async def test_nested_unvalidated_copy_is_rejected_before_any_transport(
    settings, command_request_data
):
    request = CommandRequest.model_validate(command_request_data)
    copied_terms = request.command.renew.model_copy(update={"days": True})
    copied = request.model_copy(
        update={"command": request.command.model_copy(update={"renew": copied_terms})}
    )
    calls = []

    def handle(message):
        calls.append(message)
        return httpx.Response(500)

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(ValidationError):
            await client.execute_command(copied)
        with pytest.raises(ValidationError):
            await client.command_status(copied)
    assert not calls
