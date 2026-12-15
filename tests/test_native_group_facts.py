"""Existing group/config/node GETs supply selection facts without integration storage."""

import asyncio

import httpx
import pytest
from pydantic import ValidationError

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from tests.native_panel_fixtures import envelope
from tests.native_panel_fixtures import native_settings as native_settings

GROUP = "Example Group"


def node_memberships():
    return {
        "nodes": [
            {"id": 2, "groups": [GROUP], "enable": False, "address": "node.example.test"},
            {"id": 1, "groups": [GROUP, "Other"]},
            {"id": 3, "groups": ["Other"]},
        ]
    }


def ip_settings(**changes):
    return {"enabled": True, "default_limit": 3, "groups": [], "revision": 10, **changes}


def transport(calls, *, nodes=None, policy=None, names=None):
    def handle(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.headers["Token"] == "synthetic-native-token"
        path = request.url.path.removeprefix("/example/apiv2/")
        data = {
            "antiabuse/groups": names if names is not None else [GROUP],
            "nodes": nodes if nodes is not None else node_memberships(),
            "antiabuse/settings": policy if policy is not None else ip_settings(),
        }
        return httpx.Response(200, json=envelope(data[path]))

    return httpx.MockTransport(handle)


async def test_group_facts_use_native_names_membership_and_config_without_setup(native_settings):
    calls = []
    async with NativePanelClient(native_settings, transport=transport(calls)) as panel:
        facts = await panel.group_facts(GROUP)
    assert facts.name == GROUP
    assert facts.node_ids == (1, 2)
    assert facts.locations_count == 2
    assert facts.ip_limit.mode == "limited"
    assert facts.ip_limit.limit == 3
    assert {request.url.path for request in calls} == {
        "/example/apiv2/antiabuse/groups",
        "/example/apiv2/nodes",
        "/example/apiv2/antiabuse/settings",
    }
    assert len(calls) == 3
    assert not hasattr(facts, "revision")
    assert not hasattr(facts, "panel_id")
    assert "node.example.test" not in facts.model_dump_json()


@pytest.mark.parametrize(
    "policy,mode,limit",
    [
        (ip_settings(), "limited", 3),
        (ip_settings(default_limit=0), "unlimited", None),
        (ip_settings(groups=[{"group": GROUP, "limit": 0}]), "unlimited", None),
        (ip_settings(groups=[{"group": GROUP, "limit": 7}]), "limited", 7),
        (ip_settings(enabled=False, groups=[{"group": GROUP, "limit": 7}]), "unlimited", None),
        (ip_settings(groups=[{"group": "Other", "limit": 0}]), "limited", 3),
        (ip_settings(default_limit=2**32 - 1), "limited", 2**32 - 1),
    ],
)
async def test_ip_projection_retains_native_override_zero_fallback_and_global_disable(
    native_settings, policy, mode, limit
):
    async with NativePanelClient(native_settings, transport=transport([], policy=policy)) as panel:
        facts = await panel.group_facts(GROUP)
    assert facts.ip_limit.mode == mode
    assert facts.ip_limit.limit == limit


async def test_local_only_group_has_known_zero_locations_not_unknown(native_settings):
    async with NativePanelClient(
        native_settings, transport=transport([], nodes={"nodes": []})
    ) as panel:
        facts = await panel.group_facts(GROUP)
    assert facts.node_ids == ()
    assert facts.locations_count == 0


async def test_missing_group_is_unavailable_without_fetching_other_resources(native_settings):
    calls = []
    async with NativePanelClient(native_settings, transport=transport(calls, names=[])) as panel:
        with pytest.raises(PanelError, match="group_unavailable"):
            await panel.group_facts(GROUP)
    assert len(calls) == 1


@pytest.mark.parametrize("name", ["", None, True, 1])
async def test_invalid_name_fails_before_network(native_settings, name):
    calls = []
    async with NativePanelClient(native_settings, transport=transport(calls)) as panel:
        with pytest.raises(ValidationError):
            await panel.group_facts(name)
    assert calls == []


@pytest.mark.parametrize(
    "nodes",
    [
        {},
        {"nodes": None},
        {"nodes": [{"id": 1}]},
        {"nodes": [{"id": True, "groups": [GROUP]}]},
        {"nodes": [{"id": 1, "groups": [GROUP]}, {"id": 1, "groups": []}]},
        {"nodes": [{"id": 1, "groups": [GROUP, GROUP]}]},
    ],
)
async def test_unknown_or_conflicting_membership_is_not_zero_locations(native_settings, nodes):
    async with NativePanelClient(native_settings, transport=transport([], nodes=nodes)) as panel:
        with pytest.raises(PanelError):
            await panel.group_facts(GROUP)


@pytest.mark.parametrize(
    "policy",
    [
        {},
        ip_settings(enabled=1),
        ip_settings(default_limit=-1),
        ip_settings(default_limit=2**32),
        ip_settings(groups=None),
        ip_settings(groups=[{"group": GROUP, "limit": "3"}]),
        ip_settings(groups=[{"group": GROUP, "limit": 3}, {"group": GROUP, "limit": 3}]),
    ],
)
async def test_unavailable_ip_policy_is_not_invented_as_unlimited(native_settings, policy):
    async with NativePanelClient(native_settings, transport=transport([], policy=policy)) as panel:
        with pytest.raises(PanelError, match="protocol_error"):
            await panel.group_facts(GROUP)


async def test_fingerprint_detects_reassignment_even_when_location_count_is_unchanged(
    native_settings,
):
    async with NativePanelClient(native_settings, transport=transport([])) as panel:
        initial = await panel.group_facts(GROUP)
    async with NativePanelClient(
        native_settings,
        transport=transport(
            [], nodes={"nodes": [{"id": 1, "groups": [GROUP]}, {"id": 4, "groups": [GROUP]}]}
        ),
    ) as panel:
        changed = await panel.group_facts(GROUP)
    assert initial.locations_count == changed.locations_count
    assert initial.fingerprint() != changed.fingerprint()
    assert len(initial.fingerprint()) == 64


async def test_one_failed_read_awaits_other_inflight_read_before_returning(native_settings):
    completed = []

    async def handle(request):
        if request.url.path.endswith("/groups"):
            return httpx.Response(200, json=envelope([GROUP]))
        if request.url.path.endswith("/nodes"):
            return httpx.Response(503, text="synthetic-sensitive-error")
        await asyncio.sleep(0)
        completed.append("settings")
        return httpx.Response(200, json=envelope(ip_settings()))

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as panel:
        with pytest.raises(PanelError, match="unexpected_response"):
            await panel.group_facts(GROUP)
    assert completed == ["settings"]


def test_copied_invalid_facts_cannot_produce_a_valid_observation_hash():
    facts = NativeGroupFacts(
        name=GROUP, node_ids=(1,), ip_limit={"mode": "unlimited", "limit": None}
    )
    broken = facts.model_copy(update={"node_ids": (True,)})
    with pytest.raises(ValidationError):
        broken.fingerprint()
