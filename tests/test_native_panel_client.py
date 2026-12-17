"""Existing native GET routes work without enrollment, writes or a panel identity table."""

import asyncio
import json

import httpx
import pytest
from pydantic import ValidationError

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import MAX_RESPONSE_BYTES, NativePanelClient
from sui_bot.integrations.panel.native.settings import NativePanelSettings
from tests.native_panel_fixtures import API_ROOT, detail, envelope, summary
from tests.native_panel_fixtures import native_settings as native_settings


async def test_native_client_list_detail_and_group_names_use_only_current_get_routes(
    native_settings,
):
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.headers["Token"] == "synthetic-native-token"
        assert request.url.path.startswith("/example/apiv2/")
        assert "/bot/" not in request.url.path
        if request.url.path.endswith("/antiabuse/groups"):
            return httpx.Response(200, json=envelope(["Example Group", " Empty Group "]))
        if request.url.params:
            assert dict(request.url.params) == {"id": "10"}
            return httpx.Response(200, json=envelope({"clients": [detail()]}))
        return httpx.Response(200, json=envelope({"clients": [summary()]}))

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as client:
        listed = await client.clients()
        full = await client.client(10)
        groups = await client.group_names()
    assert len(calls) == 3
    assert listed[0].name == "example-client"
    assert full.name == "example-client"
    assert full.auto_reset
    assert full.total_up == 50
    assert full.up == 5
    assert not hasattr(listed[0], "total_up")
    assert groups == ("Example Group", " Empty Group ")
    assert "synthetic-vpn-key" not in repr(full)
    assert "synthetic-vpn-key" not in full.model_dump_json()
    assert "TGID" not in repr(listed[0])
    assert "synthetic-native-token" not in repr(native_settings)


@pytest.mark.parametrize("action,obj", [("clients", {"clients": []}), ("group_names", [])])
async def test_explicit_native_empty_is_distinct_from_failed_read(native_settings, action, obj):
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=envelope(obj))),
    ) as client:
        assert await getattr(client, action)() == ()


@pytest.mark.parametrize("success", [False, 1, "true", None])
async def test_http_success_without_valid_native_success_is_not_data(native_settings, success):
    body = envelope({"clients": []}, success=success, msg="synthetic-sensitive-error")
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body)),
    ) as client:
        with pytest.raises(PanelError) as caught:
            await client.clients()
    assert "synthetic-sensitive-error" not in repr(caught.value)


@pytest.mark.parametrize(
    "body",
    [
        b"not-json",
        b"[]",
        b'{"success":true,"obj":{"clients":[]}}',
        b'{"success":true,"msg":"","obj":null}',
        b'{"success":true,"msg":"","obj":{}}',
        b'{"success":true,"success":false,"msg":"","obj":{"clients":[]}}',
        b'{"success":true,"msg":"","obj":{"clients":[],"clients":[]}}',
        b'{"success":true,"msg":"","obj":{"clients":[],"invalid":NaN}}',
        b"\xff",
    ],
)
async def test_invalid_or_duplicate_native_json_is_not_an_empty_directory(native_settings, body):
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body)),
    ) as client:
        with pytest.raises(PanelError, match="protocol_error"):
            await client.clients()


@pytest.mark.parametrize("field,value", [("id", True), ("up", "5"), ("volume", -1), ("enable", 1)])
async def test_client_projection_rejects_inexact_native_values(native_settings, field, value):
    body = envelope({"clients": [summary(**{field: value})]})
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body)),
    ) as client:
        with pytest.raises(PanelError, match="protocol_error"):
            await client.clients()


async def test_reduced_card_cannot_masquerade_as_full_detail(native_settings):
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=envelope({"clients": [summary()]}))
        ),
    ) as client:
        with pytest.raises(PanelError, match="protocol_error"):
            await client.client(10)


@pytest.mark.parametrize("cards", [[detail(id=11)], [detail(), detail(id=11)]])
async def test_detail_identity_is_correlated_to_exact_requested_client(native_settings, cards):
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=envelope({"clients": cards}))
        ),
    ) as client:
        with pytest.raises(PanelError, match="client_identity_conflict"):
            await client.client(10)


async def test_empty_detail_is_unavailable_not_an_invented_client(native_settings):
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=envelope({"clients": []}))
        ),
    ) as client:
        with pytest.raises(PanelError, match="client_unavailable"):
            await client.client(10)


async def test_duplicate_client_ids_are_an_integrity_error(native_settings):
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=envelope({"clients": [summary(), summary()]}))
        ),
    ) as client:
        with pytest.raises(PanelError, match="client_identity_conflict"):
            await client.clients()


@pytest.mark.parametrize("groups", [["A", "A"], [""], [1], None, {"groups": []}])
async def test_invalid_native_group_names_are_not_coerced_or_guessed(native_settings, groups):
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=envelope(groups))),
    ) as client:
        with pytest.raises(PanelError, match="protocol_error"):
            await client.group_names()


@pytest.mark.parametrize("identifier", [0, -1, True, "10", 1.0, 2**63])
async def test_invalid_client_reference_fails_before_network(native_settings, identifier):
    calls = []
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(lambda request: calls.append(request)),
    ) as client:
        with pytest.raises(ValidationError):
            await client.client(identifier)
    assert calls == []


@pytest.mark.parametrize("status", [301, 302, 401, 403, 404, 429, 500])
async def test_native_http_errors_do_not_follow_redirects_or_reveal_bodies(native_settings, status):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(
            status,
            text="synthetic-sensitive-diagnostic",
            headers={"Location": "https://other.example.test/steal"},
        )

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelError) as caught:
            await client.clients()
    assert len(calls) == 1
    assert caught.value.status == status
    assert caught.value.retryable == (status == 429 or status >= 500)
    assert "synthetic-sensitive-diagnostic" not in str(caught.value)


async def test_native_transport_timeout_is_bounded_redacted_and_not_retried(native_settings):
    calls = []

    def handle(request):
        calls.append(request)
        raise httpx.ReadTimeout("synthetic-sensitive-diagnostic", request=request)

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelError, match="transport_error") as caught:
            await client.clients()
    assert caught.value.retryable
    assert len(calls) == 1


async def test_cancelled_native_read_is_not_swallowed(native_settings):
    async def handle(request):
        raise asyncio.CancelledError()

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(asyncio.CancelledError):
            await client.clients()


async def test_decompressed_native_response_has_a_fixed_size_budget(native_settings):
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=b"x" * (MAX_RESPONSE_BYTES + 1))
        ),
    ) as client:
        with pytest.raises(PanelError, match="response_too_large"):
            await client.clients()


@pytest.mark.parametrize(
    "url",
    [
        "http://panel.example.test/apiv2/",
        "https://user:secret@panel.example.test/apiv2/",
        API_ROOT + "?token=secret",
        API_ROOT + "#secret",
        "https://panel.example.test/apiv2/bot/v1/",
        "https://panel.example.test/%2Fapiv2/",
        "https://panel.example.test/a//apiv2/",
        "https://[invalid/apiv2/",
        "https://panel.example.test:0/apiv2/",
    ],
)
def test_native_settings_require_the_real_https_api_root(native_settings, url):
    data = native_settings.model_dump()
    with pytest.raises(ValidationError):
        NativePanelSettings.model_validate({**data, "api_url": url})


def test_native_root_normalization_and_file_header_validation(native_settings):
    value = NativePanelSettings.model_validate(
        {**native_settings.model_dump(), "api_url": API_ROOT.rstrip("/")}
    )
    assert value.api_url == API_ROOT
    native_settings.token_file.write_text("bad\nheader")
    with pytest.raises(ValueError, match="native panel token file"):
        NativePanelClient(native_settings)


async def test_native_card_payload_is_not_retained_as_a_second_registry(native_settings):
    body = json.dumps(envelope({"clients": [detail()]})).encode()
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body)),
    ) as client:
        result = await client.client(10)
    assert not hasattr(result, "config")
    assert not hasattr(result, "links")
    assert result.name == "example-client"


@pytest.mark.parametrize("links", [None, [{"uri": 1}], "untrusted", [{"uri": "example"}]])
async def test_sensitive_link_projection_is_opt_in_and_strict(native_settings, links):
    def handle(request):
        assert request.method == "GET"
        return httpx.Response(200, json=envelope({"clients": [detail(links=links)]}))

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as client:
        assert not hasattr(await client.client(10), "links")
        if links == [{"uri": "example"}]:
            card = await client.linked_client(10)
            assert card.links == links
            assert "links=" not in repr(card)
            assert "synthetic-vpn-key" not in card.model_dump_json()
        else:
            with pytest.raises(PanelError):
                await client.linked_client(10)
