"""The existing native converter checks panel-side feeds without a client mutation."""

from urllib.parse import parse_qs

import httpx
import pytest

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from tests.native_panel_fixtures import envelope
from tests.native_panel_fixtures import native_settings as native_settings

URL = "http://127.0.0.1:18080/example.txt"


async def test_existing_conversion_posts_normal_link_form_and_discards_native_keys(native_settings):
    calls = []

    def handle(request):
        calls.append(request)
        assert request.url.path == "/example/apiv2/subConvert"
        assert request.method == "POST"
        assert request.headers["Token"] == "synthetic-native-token"
        assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"
        assert parse_qs(request.content.decode()) == {"link": [URL]}
        return httpx.Response(
            200,
            json=envelope(
                [
                    {"type": "vless", "uuid": "synthetic-private-key"},
                    {"type": "socks", "password": "synthetic-private-key"},
                ]
            ),
        )

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as client:
        assert await client.check_external_subscription(URL) == 2
    assert len(calls) == 1


@pytest.mark.parametrize(
    "value", [None, {}, [], [None], [{}], [{"type": 1}], [{"type": ""}], [{"type": "vless"}] * 1001]
)
async def test_unusable_or_oversized_conversion_is_not_success(native_settings, value):
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=envelope(value))),
    ) as client:
        with pytest.raises(PanelError, match="protocol_error"):
            await client.check_external_subscription(URL)


@pytest.mark.parametrize("status", [301, 404, 429, 500])
async def test_http_error_is_not_an_empty_valid_feed(native_settings, status):
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(status, content="synthetic-private-diagnostic")
        ),
    ) as client:
        with pytest.raises(PanelError) as failure:
            await client.check_external_subscription(URL)
        assert failure.value.code == "unexpected_response"
        assert URL not in str(failure.value)


async def test_native_rejection_redacts_source_and_diagnostic(native_settings):
    async with NativePanelClient(
        native_settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json=envelope(None, success=False, msg="synthetic-private-diagnostic")
            )
        ),
    ) as client:
        with pytest.raises(PanelError, match="native_operation_failed") as failure:
            await client.check_external_subscription(URL)
        assert URL not in str(failure.value)
