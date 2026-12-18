"""Exercise the normal native edit envelope without echoing credentials or derived assignments."""

import json
from urllib.parse import parse_qs

import httpx
import pytest

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.creation import NewClient
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.integrations.panel.native.trial_conversion import TrialConversion
from tests.native_panel_fixtures import detail, envelope
from tests.native_panel_fixtures import native_settings as native_settings
from tests.test_catalog_drafts import NOW


@pytest.mark.parametrize("inbounds", [[], [3, 5]])
async def test_conversion_uses_native_edit_and_intentionally_resets_current_counters(
    native_settings, inbounds
):
    target = NewClient(
        name="sub_" + "a" * 32,
        desc="TGID=314 PLAN=example PERIOD=month PERIOD_DAYS=30",
        group="Paid group",
        expiry=int(NOW.timestamp()),
        volume=1024,
        autoReset=False,
        resetDays=0,
        nextReset=0,
    )
    original = detail(name=target.name, desc="TGID=314 PLAN=trial TEST") | {
        "inbounds": inbounds,
        "remark": "Keep this remark",
        "direct_nodes": [21],
        "nodes": [21, 22],
        "ip_control": {"limit": 4},
    }
    expected = TrialConversion.observe(NativeClient.model_validate(original))
    writes = []

    def handle(request):
        if request.method == "GET":
            assert request.url.params["id"] == "10"
            return httpx.Response(200, json=envelope({"clients": [original]}))
        assert request.url.path.endswith("/apiv2/save")
        data = parse_qs(request.content.decode())
        assert data["object"] == ["clients"]
        assert data["action"] == ["editbulk"]
        writes.extend(json.loads(data["data"][0]))
        return httpx.Response(200, json=envelope({}))

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as client:
        await client.convert_trial(expected, target)
        original["desc"] = "TGID=315 PLAN=trial TEST"
        with pytest.raises(PanelError, match="client_identity_conflict"):
            await client.convert_trial(expected, target)

    assert writes == [
        target.model_dump(by_alias=True)
        | {
            "id": 10,
            "inbounds": inbounds,
            "remark": "Keep this remark",
            "enable": True,
            "delayStart": False,
            "up": 0,
            "down": 0,
        }
    ]
