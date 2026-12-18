"""Verify the opt-in panel contract through a synthetic HTTP transport."""

import json
from urllib.parse import parse_qs

import httpx
import pytest

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.changes import ExistingEdit, fingerprint
from sui_bot.integrations.panel.native.client import NativePanelClient
from tests.native_panel_fixtures import detail, envelope
from tests.native_panel_fixtures import native_settings as native_settings


@pytest.mark.parametrize("stale", [False, True])
async def test_conditional_zero_pair_preserves_the_native_request(native_settings, stale):
    settings = native_settings.model_copy(update={"conditional_client_writes": True})
    card = detail(remark="", inbounds=[], up=0, down=0, links=[])
    sent = []

    def endpoint(request):
        if request.method == "GET":
            assert request.url.path.endswith("/clientForSave")
            return httpx.Response(200, json=envelope({"client": card, "revision": "a" * 64}))
        sent.append(parse_qs(request.content.decode()))
        return httpx.Response(412) if stale else httpx.Response(200, json=envelope(True))

    async with NativePanelClient(settings, transport=httpx.MockTransport(endpoint)) as panel:
        current = await panel.client(10)
        edit = ExistingEdit(
            client_id=10,
            name=current.name,
            created_at=current.created_at,
            before=fingerprint(current),
            group=current.group,
            desc=current.desc,
            enable=True,
            delay_start=False,
            expiry=500,
            volume=100,
            auto_reset=False,
            reset_days=0,
            next_reset=0,
            reset=False,
            up=0,
            down=0,
            total_up=current.total_up,
            total_down=current.total_down,
        )
        if stale:
            with pytest.raises(PanelError) as err:
                await panel.edit_access(edit)
            assert err.value.code == "client_identity_conflict"
        else:
            await panel.edit_access(edit)
    assert len(sent) == 1
    assert sent[0]["action"] == ["editbulk"]
    assert sent[0]["revision"] == ["a" * 64]
    (saved,) = json.loads(sent[0]["data"][0])
    assert saved["up"] == saved["down"] == 0
    assert "config" not in saved
    assert "links" not in saved
