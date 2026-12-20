"""Failure classifications visible to operators without carrying private request data."""

import httpx
import pytest

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.service import PrivateLog
from tests.native_panel_fixtures import native_settings as native_settings


@pytest.mark.parametrize(
    ("error", "reason", "code"),
    [
        (httpx.ConnectError, "panel_connect_error", "connection_unavailable"),
        (httpx.ConnectTimeout, "panel_connect_timeout", "connection_unavailable"),
        (httpx.PoolTimeout, "panel_pool_timeout", "connection_unavailable"),
        (httpx.ReadTimeout, "panel_read_timeout", "transport_error"),
        (httpx.WriteTimeout, "panel_write_timeout", "transport_error"),
        (httpx.ReadError, "panel_transport_error", "transport_error"),
        (TimeoutError, "panel_deadline", "transport_error"),
    ],
)
async def test_failure_retains_class_and_hides_request(
    native_settings, caplog, error, reason, code
):
    calls = []

    def fail(request):
        calls.append(request)
        raise error(f"private marker {request.url} {request.headers['Token']}")

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(fail)) as client:
        with pytest.raises(PanelError) as caught:
            await client.client_ip(12345)
    assert len(calls) == 1
    assert caught.value.code == code
    assert caught.value.retryable
    records = [r for r in caplog.records if r.name == "sui_bot.integrations.panel.transport"]
    assert len(records) == 1
    record = records[0]
    assert record.exc_info is None
    assert PrivateLog().format(record) == f"WARNING {record.name} {reason}"
    assert record.getMessage() == reason
    assert "private marker" not in repr(record.__dict__)
    assert "synthetic-native-token" not in repr(record.__dict__)
    assert str(calls[0].url) not in repr(record.__dict__)


@pytest.mark.parametrize(
    ("trace", "phase"),
    [
        ("connection.connect_tcp.started", "connect"),
        ("connection.start_tls.started", "connect"),
        ("http11.send_request_headers.started", "write"),
        ("http11.receive_response_headers.started", "read"),
        ("http11.receive_response_body.started", "read"),
    ],
)
async def test_outer_deadline_reports_only_last_phase(native_settings, caplog, trace, phase):
    async def stop(request):
        await request.extensions["trace"](trace, {"request": request})
        await request.extensions["trace"]("http11.response_closed.started", {})
        raise TimeoutError("sensitive")

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(stop)) as client:
        with pytest.raises(PanelError, match="transport_error"):
            await client.clients()
    record = next(r for r in caplog.records if r.name == "sui_bot.integrations.panel.transport")
    assert PrivateLog().format(record).endswith(f" panel_deadline_{phase}")
    assert record.args == ()
    assert "sensitive" not in repr(record.__dict__)
