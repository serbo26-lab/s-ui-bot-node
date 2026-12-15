"""Invented native wire examples; never copied from a deployed client card."""

import pytest

from sui_bot.integrations.panel.native.settings import NativePanelSettings

API_ROOT = "https://panel.example.test/example/apiv2/"


@pytest.fixture
def native_settings(tmp_path):
    token = tmp_path / "native-token"
    token.write_text("synthetic-native-token\n")
    return NativePanelSettings(api_url=API_ROOT, token_file=token)


def summary(**changes):
    return {
        "id": 10,
        "enable": True,
        "name": "example-client",
        "desc": "TGID=100 PLAN=sample_demo",
        "group": "Example Group",
        "expiry": 0,
        "volume": 0,
        "up": 5,
        "down": 7,
        "createdAt": 1,
        "onlineAt": 2,
        **changes,
    }


def detail(**changes):
    return {
        **summary(),
        "delayStart": False,
        "autoReset": True,
        "resetDays": 30,
        "nextReset": 100,
        "totalUp": 50,
        "totalDown": 70,
        "config": {"vless": {"uuid": "synthetic-vpn-key"}},
        "links": [{"uri": "vless://synthetic-vpn-key@example.test"}],
        "direct_nodes": [1],
        **changes,
    }


def envelope(obj, *, success=True, msg=""):
    return {"success": success, "msg": msg, "obj": obj}
