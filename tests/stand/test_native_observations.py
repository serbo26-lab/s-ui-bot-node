"""Opt-in format and observation contract through the isolated real panel."""

import json
import sqlite3
import time

import httpx

from sui_bot.integrations.panel.native.changes import fingerprint
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.subscriptions import (
    DEFAULT_VISIBLE,
    LEGACY_DELIVERY,
    SubscriptionURLs,
)
from sui_bot.telegram.subscriptions.links import display_entries
from tests.stand.test_native_runtime import local_panel as local_panel

FORMATS = ("plain", "happ", "clash", "json")
HISTORY_FORMATS = frozenset(FORMATS) | {"shadowrocket"}


async def settings_patch(panel, **values):
    await panel._write("save", {"object": "settings", "action": "set", "data": json.dumps(values)})


async def history(panel):
    observed = (await panel.client(1)).subscription_fetches
    assert observed is not None
    assert set(observed) == HISTORY_FORMATS
    return observed


async def legacy_bodies(http, links):
    bodies = {}
    for kind in FORMATS:
        response = await http.get(links.address(kind))
        assert response.status_code == 200, kind
        bodies[kind] = response.content
    return bodies


async def enable_shadowrocket(panel, http, base):
    await settings_patch(
        panel,
        subShadowrocket="true",
        subShadowrocketConf=(
            "[General]\nupdate-url = https://fixture.invalid/template\n[Rule]\nFINAL,PROXY\n"
        ),
        subImportEnabled="true",
    )
    current = await panel.subscription_context()
    assert current.delivery_formats == HISTORY_FORMATS
    sr = await panel.shadowrocket_links(1, "example")
    assert sr is not None
    assert sr.rules
    assert sr.install
    assert await panel.shadowrocket_links(2, "paused") is None
    assert (await http.head(sr.servers)).status_code == 200
    rules = await http.get(sr.rules)
    assert rules.status_code == 200
    assert sr.rules in rules.text
    assert "fixture.invalid/template" not in rules.text
    install = await http.get(sr.install)
    assert install.status_code == 200
    assert "Shadowrocket" in install.text
    assert (await history(panel))["shadowrocket"] == 0
    urls = SubscriptionURLs.from_native(
        base, "example", current.formats, current.delivery_formats, sr
    )
    assert {kind for kind, _ in display_entries(urls, DEFAULT_VISIBLE)} == {"happ", "clash"}
    assert [kind for kind, _ in display_entries(urls, frozenset({"shadowrocket"}))] == [
        "shadowrocket",
        "shadowrocket.rules",
    ]
    assert urls.import_page("shadowrocket") == sr.install
    response = await http.get(sr.servers)
    assert response.status_code == 200
    assert "proxies:" in response.text
    assert (await history(panel))["shadowrocket"] > 0
    forged = sr.rules.replace("/shadowrocket.conf", "x/shadowrocket.conf")
    assert (await http.get(forged)).status_code == 400
    return urls, sr


async def disable_independent_controls(panel, http, sr):
    await settings_patch(panel, subImportEnabled="false")
    current = await panel.subscription_context()
    off = await panel.shadowrocket_links(1, "example")
    assert off is not None
    assert off.servers == sr.servers
    assert off.rules == sr.rules
    assert off.install is None
    assert "shadowrocket" in current.delivery_formats
    assert not current.formats
    assert (await http.get(off.servers)).status_code == 200
    assert (await http.get(off.rules)).status_code == 200
    assert (await http.get(sr.install)).status_code == 400
    await settings_patch(panel, subShadowrocket="false", subImportEnabled="true")
    assert (await panel.subscription_context()).delivery_formats == LEGACY_DELIVERY
    assert await panel.shadowrocket_links(1, "example") is None
    assert (await http.get(sr.servers)).status_code == 400
    assert (await http.get(sr.rules)).status_code == 400


async def test_real_native_format_switches_and_observation(local_panel):
    settings, trust, base = local_panel
    async with (
        NativePanelClient(settings, transport=httpx.AsyncHTTPTransport(verify=trust)) as panel,
        httpx.AsyncClient(verify=trust, trust_env=False) as http,
    ):
        original = await panel.client(1)
        assert not any((await history(panel)).values())
        ctx = await panel.subscription_context()
        assert ctx.delivery_formats == LEGACY_DELIVERY
        assert await panel.shadowrocket_links(1, "example") is None
        legacy = SubscriptionURLs.from_native(base, "example", ctx.formats, ctx.delivery_formats)
        for kind in FORMATS:
            assert (await http.head(legacy.address(kind))).status_code == 200
        assert not any((await history(panel)).values())
        baseline = await legacy_bodies(http, legacy)
        observed = await history(panel)
        assert all(observed[kind] > 0 for kind in FORMATS)
        assert observed["shadowrocket"] == 0
        urls, sr = await enable_shadowrocket(panel, http, base)
        assert await legacy_bodies(http, urls) == baseline
        await disable_independent_controls(panel, http, sr)
        assert await legacy_bodies(http, legacy) == baseline
        after = await panel.client(1)
        # Delivery timestamps must not alter commercial facts or write preconditions.
        assert original.model_dump() == after.model_dump()
        assert fingerprint(original) == fingerprint(after)
        assert original.save_revision == after.save_revision


async def test_real_native_ip_excess_identity_and_history(local_panel, tmp_path):
    settings, trust, _ = local_panel
    async with NativePanelClient(
        settings, transport=httpx.AsyncHTTPTransport(verify=trust)
    ) as panel:
        card = await panel.client(1)
        current = await panel.client_ip(1)
        assert current is not None
        assert current.client_created_at == card.created_at
        assert current.last_exceeded_at == 0
        assert await panel.client_ip(999999) is None
        at = int(time.time()) - 10
        # Seed the durable result of an already-confirmed episode. Underlying
        # transition and actual IP admission are covered by the native Go suite.
        with sqlite3.connect(tmp_path / "s-ui.db") as db:
            db.execute(
                "INSERT INTO ip_control_excess (client_id,created_at,last_exceeded_at,active)"
                " VALUES (?,?,?,0)",
                (1, card.created_at, at),
            )
        observed = await panel.client_ip(1)
        assert observed is not None
        assert observed.last_exceeded_at == at
        # An old identity at the same numeric client ID cannot leak into the new card.
        with sqlite3.connect(tmp_path / "s-ui.db") as db:
            db.execute("UPDATE ip_control_excess SET created_at=created_at+1 WHERE client_id=1")
        stale = await panel.client_ip(1)
        assert stale is not None
        assert stale.client_created_at == card.created_at
        assert stale.last_exceeded_at == 0
