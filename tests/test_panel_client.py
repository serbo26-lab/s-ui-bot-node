"""Prove ownership, wire compatibility and bounded failure behavior without a panel."""

import asyncio
import json
import traceback
from copy import deepcopy
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from sui_bot.integrations.panel.client import MAX_RESPONSE_BYTES, PanelClient
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.models import Subscription, Usage
from sui_bot.integrations.panel.settings import PanelSettings

API_ROOT = "https://panel.example.test/v168/apiv2/bot/v1/"
CUSTOMER = "customer-one"


@pytest.fixture
def settings(tmp_path: Path) -> PanelSettings:
    path = tmp_path / "panel-token"
    path.write_text("synthetic-integration-token\n")
    return PanelSettings(api_url=API_ROOT, expected_panel_id="panel-lab", token_file=path)


@pytest.fixture
def fixture() -> dict:
    path = Path(__file__).parent / "fixtures" / "panel" / "v1.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "url",
    [
        "http://panel.example.test/apiv2/bot/v1/",
        "https://user:password@panel.example.test/apiv2/bot/v1/",
        API_ROOT + "?token=secret",
        API_ROOT + "#fragment",
        "https://panel.example.test/apiv2/",
        "not-a-url",
        "https://[invalid",
        "https://panel.example.test:invalid/apiv2/bot/v1/",
    ],
)
def test_settings_accept_only_a_clean_https_integration_root(settings, url) -> None:
    data = settings.model_dump()
    data["api_url"] = url
    with pytest.raises(ValidationError):
        PanelSettings.model_validate(data)


def test_tokens_are_separate_and_invalid_header_values_fail(settings) -> None:
    assert settings.token().get_secret_value() == "synthetic-integration-token"
    assert "synthetic-integration-token" not in repr(settings)
    settings.token_file.write_text("a header\ninjection")
    with pytest.raises(ValueError, match="token file"):
        settings.token()


async def test_paginated_reads_use_namespace_token_and_owner_query(settings, fixture) -> None:
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.method == "GET"
        assert request.headers["Token"] == "synthetic-integration-token"
        assert request.url.path.startswith("/v168/apiv2/bot/v1/")
        path = request.url.path.removeprefix("/v168/apiv2/bot/v1/")
        key = {
            "capabilities": "capabilities",
            "access-profiles": "profiles",
            f"customers/{CUSTOMER}/subscriptions": "subscriptions",
            "subscriptions/42": "subscription",
        }[path]
        return httpx.Response(200, json=fixture[key])

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        profiles = await client.access_profiles(limit=10, cursor="opaque/+?=cursor")
        subscriptions = await client.subscriptions(CUSTOMER, limit=1)
        detail = await client.subscription(CUSTOMER, "42")
    assert len(calls) == 4
    assert calls[1].url.params["cursor"] == "opaque/+?=cursor"
    assert calls[-1].url.params["customer_ref"] == CUSTOMER
    assert profiles.next_cursor == "profile:next/+="
    assert subscriptions.items[0].id == detail.id
    assert detail.usage.up_bytes == 0
    assert detail.usage.quota_bytes is None
    assert "synthetic-secret" not in repr(detail)
    assert "synthetic-secret" not in repr(detail.links)
    assert detail.links.ordinary.get_secret_value().endswith("synthetic-secret")


@pytest.mark.parametrize("field,value", [("panel_id", "wrong-panel"), ("contract_version", "2")])
async def test_capability_failure_prevents_subscription_reads(settings, fixture, field, value):
    calls = []
    payload = {**fixture["capabilities"], field: value}

    def handle(request):
        calls.append(request)
        return httpx.Response(200, json=payload)

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelError):
            await client.subscription(CUSTOMER, "42")
    assert len(calls) == 1
    assert calls[0].url.path.endswith("/capabilities")


@pytest.mark.parametrize("detail", [False, True])
async def test_cross_customer_response_is_not_exposed(settings, fixture, detail):
    fixture["subscription"]["customer_ref"] = "another-customer"
    fixture["subscriptions"]["items"][0]["customer_ref"] = "another-customer"

    def handle(request):
        key = (
            "capabilities"
            if request.url.path.endswith("capabilities")
            else ("subscription" if detail else "subscriptions")
        )
        return httpx.Response(200, json=fixture[key])

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelError, match="owner_mismatch"):
            if detail:
                await client.subscription(CUSTOMER, "42")
            else:
                await client.subscriptions(CUSTOMER)


async def test_same_owner_wrong_subscription_is_not_exposed(settings, fixture):
    fixture["subscription"]["id"] = "43"

    def handle(request):
        key = "capabilities" if request.url.path.endswith("capabilities") else "subscription"
        return httpx.Response(200, json=fixture[key])

    client = PanelClient(settings, transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(PanelError, match="owner_mismatch"):
            await client.subscription(CUSTOMER, "42")
    finally:
        await client.aclose()


@pytest.mark.parametrize(
    "limit,cursor", [(0, None), (101, None), (True, None), (2, ""), (2, "x" * 2049)]
)
async def test_invalid_page_requests_never_reach_transport(settings, limit, cursor):
    def handle(request):
        pytest.fail("Invalid local arguments reached the network")

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(ValueError):
            await client.access_profiles(limit=limit, cursor=cursor)


async def test_panel_maximum_page_size_is_respected(settings, fixture):
    fixture["capabilities"]["max_page_size"] = 5
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=fixture["capabilities"])
    )
    async with PanelClient(settings, transport=transport) as client:
        with pytest.raises(ValueError, match="capability"):
            await client.access_profiles(limit=10)


@pytest.mark.parametrize("identifier", ["../escape", "customer?query=1", "user/other"])
async def test_path_identifiers_cannot_change_endpoint(settings, identifier):
    async with PanelClient(settings) as client:
        with pytest.raises(ValidationError):
            await client.subscriptions(identifier)
        with pytest.raises(ValidationError):
            await client.subscription(CUSTOMER, identifier)


@pytest.mark.parametrize(
    "status,payload,expected,retryable",
    [
        (401, {"error": {"code": "token_rejected", "retryable": True}}, "token_rejected", False),
        (429, {"error": {"code": "rate_limited", "retryable": True}}, "rate_limited", True),
        (503, {"error": {"code": "unavailable", "retryable": False}}, "unavailable", False),
        (500, {"unexpected": "secret payload"}, "unexpected_response", True),
        (302, {"redirect": "https://outside.example"}, "unexpected_response", False),
        (200, {"success": False, "msg": "legacy envelope"}, "protocol_error", False),
        (200, {"error": {"code": "not_found", "retryable": False}}, "protocol_error", False),
    ],
)
async def test_failures_are_explicit_and_never_automatically_retried(
    settings, status, payload, expected, retryable
):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(status, json=payload, headers={"Location": "https://outside.example"})

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelError) as error:
            await client.capabilities()
    assert error.value.code == expected
    assert error.value.retryable is retryable
    assert len(calls) == 1
    assert "secret payload" not in str(error.value)


@pytest.mark.parametrize("outcome", ["timeout", "oversized", "invalid_json", "cancelled"])
async def test_transport_boundaries_and_cancellation(settings, outcome):
    def handle(request):
        if outcome == "timeout":
            raise httpx.ReadTimeout("synthetic-secret URL", request=request)
        if outcome == "cancelled":
            raise asyncio.CancelledError
        content = b"x" * (MAX_RESPONSE_BYTES + 1) if outcome == "oversized" else b"not JSON"
        return httpx.Response(200, content=content)

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        if outcome == "cancelled":
            with pytest.raises(asyncio.CancelledError):
                await client.capabilities()
        else:
            with pytest.raises(PanelError) as error:
                await client.capabilities()
            trace = "".join(traceback.format_exception(error.value))
            assert "synthetic-secret" not in trace
            assert (
                error.value.code
                == {
                    "timeout": "transport_error",
                    "oversized": "response_too_large",
                    "invalid_json": "protocol_error",
                }[outcome]
            )


async def test_whole_request_deadline_bounds_a_trickling_response(settings):
    class Trickle(httpx.AsyncByteStream):
        async def __aiter__(self):
            while True:
                await asyncio.sleep(0.002)
                yield b" "

    settings = settings.model_copy(update={"timeout_seconds": 0.02})
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=Trickle()))
    async with PanelClient(settings, transport=transport) as client:
        async with asyncio.timeout(1):
            with pytest.raises(PanelError, match="transport_error"):
                await client.capabilities()


def test_unknown_usage_is_distinct_from_zero_and_incomplete_data_is_rejected(fixture):
    value = deepcopy(fixture["subscription"])
    value["usage"] = {
        "up_bytes": None,
        "down_bytes": None,
        "quota_bytes": None,
        "measured_at": None,
        "availability": "unavailable",
    }
    subscription = Subscription.model_validate(value)
    assert subscription.usage.up_bytes is None
    assert subscription.access_state == "active"
    value["usage"]["availability"] = "available"
    with pytest.raises(ValidationError):
        Usage.model_validate(value["usage"])
    value["usage"]["up_bytes"] = -1
    with pytest.raises(ValidationError):
        Subscription.model_validate(value)
