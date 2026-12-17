"""Group projections keep unavailable facts explicit and recheck selected profile identity."""

from copy import deepcopy

import httpx
import pytest
from pydantic import ValidationError

from sui_bot.integrations.panel.errors import PanelError
from tests.support.rejected_panel.client import PanelClient
from tests.support.rejected_panel.models import AccessProfile, AssignedLocations, IPLimit
from tests.test_panel_client import fixture as fixture
from tests.test_panel_client import settings as settings


@pytest.mark.parametrize(
    "value",
    [
        {"count": None, "availability": "available"},
        {"count": 0, "availability": "unavailable"},
        {"count": -1, "availability": "available"},
        {"count": True, "availability": "available"},
        {"count": "3", "availability": "available"},
        {"count": 0, "availability": "unknown"},
    ],
)
def test_location_count_does_not_guess_unknown_as_zero(value):
    with pytest.raises(ValidationError):
        AssignedLocations.model_validate(value)


@pytest.mark.parametrize(
    "value",
    [
        {"mode": "limited", "limit": None},
        {"mode": "limited", "limit": 0},
        {"mode": "limited", "limit": -1},
        {"mode": "limited", "limit": True},
        {"mode": "limited", "limit": "2"},
        {"mode": "limited", "limit": 1 << 32},
        {"mode": "unlimited", "limit": 1},
        {"mode": "unavailable", "limit": 0},
        {"mode": "unavailable", "limit": 2},
        {"mode": "unknown", "limit": None},
    ],
)
def test_ip_limit_states_have_no_ambiguous_zero_or_implicit_coercion(value):
    with pytest.raises(ValidationError):
        IPLimit.model_validate(value)


def test_local_only_zero_and_unknown_counts_are_distinct_and_group_name_is_literal(fixture):
    value = deepcopy(fixture["profile"])
    value.update(
        name=" Exact Group ",
        locations={"count": 0, "availability": "available"},
        ip_limit={"mode": "unlimited", "limit": None},
    )
    local = AccessProfile.model_validate(value)
    assert local.name == " Exact Group "
    assert local.locations.count == 0
    assert local.ip_limit.mode == "unlimited"
    value.update(
        locations={"count": None, "availability": "unavailable"},
        ip_limit={"mode": "unavailable", "limit": None},
    )
    unknown = AccessProfile.model_validate(value)
    assert unknown.locations.count is None
    assert unknown.ip_limit.mode == "unavailable"


@pytest.mark.parametrize("missing", ["locations", "ip_limit"])
async def test_missing_group_facts_are_protocol_errors_instead_of_defaults(
    settings, fixture, missing
):
    payload = deepcopy(fixture["profile"])
    del payload[missing]

    def handle(request):
        value = fixture["capabilities"] if request.url.path.endswith("/capabilities") else payload
        return httpx.Response(200, json=value)

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelError, match="protocol_error"):
            await client.access_profile("profile-standard")


async def test_selected_group_read_is_bounded_and_refreshes_after_a_configuration_change(
    settings, fixture
):
    calls = []
    payload = deepcopy(fixture["profile"])

    def handle(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.headers["Token"] == "synthetic-integration-token"
        if request.url.path.endswith("/capabilities"):
            return httpx.Response(200, json=fixture["capabilities"])
        assert request.url.path.endswith("/access-profiles/profile-standard")
        assert not request.url.query
        return httpx.Response(200, json=payload)

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        first = await client.access_profile("profile-standard")
        payload["revision"] = 5
        payload["ip_limit"] = {"mode": "unlimited", "limit": None}
        second = await client.access_profile("profile-standard")
    assert len(calls) == 3
    assert first.revision == 4
    assert first.ip_limit.limit == 2
    assert second.revision == 5
    assert second.ip_limit.mode == "unlimited"


async def test_wrong_profile_identity_is_rejected_even_when_its_facts_are_valid(settings, fixture):
    value = {**fixture["profile"], "id": "other-profile"}

    def handle(request):
        return httpx.Response(
            200,
            json=fixture["capabilities"] if request.url.path.endswith("/capabilities") else value,
        )

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PanelError, match="profile_mismatch"):
            await client.access_profile("profile-standard")


@pytest.mark.parametrize("identifier", ["../escape", "profile?query=1", "user/other"])
async def test_invalid_profile_ids_cannot_change_the_endpoint(settings, identifier):
    def handle(request):
        pytest.fail("Invalid profile ID reached the transport")

    async with PanelClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(ValidationError):
            await client.access_profile(identifier)
