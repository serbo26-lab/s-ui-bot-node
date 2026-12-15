"""Native creation uses existing form Save and never generates VPN credentials."""

import json
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import ValidationError

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.creation import NewClient
from sui_bot.integrations.panel.transport import PanelTransport
from tests.native_panel_fixtures import envelope
from tests.native_panel_fixtures import native_settings as native_settings


def request_value(**changes):
    return NewClient.model_validate(
        {
            "name": "sub_" + "a" * 32,
            "desc": "TGID=100 PLAN=trial TEST",
            "group": "Synthetic group",
            "expiry": 2000,
            "volume": 100,
            "autoReset": True,
            "resetDays": 30,
            "nextReset": 1500,
            **changes,
        }
    )


async def test_normal_save_form_with_empty_credentials_and_separate_readback(native_settings):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json=envelope({"clients": []}))

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as panel:
        assert await panel.create_client(request_value()) is None
    assert len(requests) == 1
    sent = requests[0]
    assert sent.method == "POST"
    assert sent.url.path == "/example/apiv2/save"
    assert sent.headers["content-type"] == "application/x-www-form-urlencoded"
    form = parse_qs(sent.content.decode())
    assert form["object"] == ["clients"]
    assert form["action"] == ["new"]
    payload = json.loads(form["data"][0])
    assert payload["config"] == {}
    assert payload["inbounds"] == []
    assert payload["enable"]
    assert not payload["delayStart"]
    assert "nodes" not in payload
    assert "id" not in payload
    assert "password" not in payload
    assert "uuid" not in payload
    assert "TGID" not in repr(request_value())


@pytest.mark.parametrize("status", [302, 401, 429, 500])
async def test_failed_write_is_not_retried_or_redirected(native_settings, status):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(status, text="synthetic-secret-error")

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as panel:
        value = request_value()
        with pytest.raises(PanelError) as caught:
            await panel.create_client(value)
    assert len(calls) == 1
    assert "synthetic-secret-error" not in str(caught.value)


@pytest.mark.parametrize(
    "changes",
    [
        {"name": "user-generated-password"},
        {"expiry": 0},
        {"volume": -1},
        {"autoReset": False},
        {"resetDays": 0},
        {"config": {"vless": {"uuid": "secret"}}},
    ],
)
def test_invalid_or_credential_bearing_creation_fails_before_network(changes):
    with pytest.raises(ValidationError):
        request_value(**changes)


async def test_transport_refuses_ambiguous_body_encoding_before_network(native_settings):
    calls = []
    connection = PanelTransport(
        native_settings,
        limit=1024,
        transport=httpx.MockTransport(lambda request: calls.append(request)),
    )
    try:
        with pytest.raises(ValueError, match="one body encoding"):
            await connection.exchange("POST", "save", {}, content=b"{}", form={"object": "clients"})
    finally:
        await connection.aclose()
    assert calls == []
