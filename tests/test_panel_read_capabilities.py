"""Historical proposed codecs remain strict; they are not the runtime integration."""

import httpx
import pytest
from pydantic import ValidationError

from sui_bot.integrations.panel.errors import PanelError
from tests.support.rejected_panel.client import PanelClient
from tests.support.rejected_panel.models import Capabilities
from tests.test_panel_client import fixture as fixture
from tests.test_panel_client import settings as settings

READS = ("access_profiles.list", "access_profiles.get", "subscriptions.list", "subscriptions.get")


class ProposedReads:
    def __init__(self, fixture):
        self.fixture, self.capabilities, self.calls = fixture, fixture["capabilities"], []

    def __call__(self, request):
        self.calls.append(request)
        if request.url.path.endswith("/capabilities"):
            value = self.capabilities
        elif request.url.path.endswith("/access-profiles"):
            value = self.fixture["profiles"]
        else:
            value = self.fixture["profile"]
        return httpx.Response(200, json=value)


async def read(client, operation):
    if operation == "access_profiles.list":
        return await client.access_profiles()
    if operation == "access_profiles.get":
        return await client.access_profile("profile-standard")
    if operation == "subscriptions.list":
        return await client.subscriptions("customer-one")
    return await client.subscription("customer-one", "42")


@pytest.mark.parametrize("operation", READS)
async def test_nonadvertised_read_is_rejected_before_resource_request(settings, fixture, operation):
    server = ProposedReads(fixture)
    server.capabilities["supported_reads"] = []
    async with PanelClient(settings, transport=httpx.MockTransport(server)) as client:
        with pytest.raises(PanelError, match="read_not_supported") as failure:
            await read(client, operation)
    assert not failure.value.retryable
    assert len(server.calls) == 1
    assert server.calls[0].url.path.endswith("/capabilities")


async def test_group_only_contract_does_not_claim_customer_reads(settings, fixture):
    server = ProposedReads(fixture)
    server.capabilities["supported_reads"] = list(READS[:2])
    async with PanelClient(settings, transport=httpx.MockTransport(server)) as client:
        assert len((await client.access_profiles()).items) == 1
        assert (await client.access_profile("profile-standard")).name == "Standard"
        before = len(server.calls)
        with pytest.raises(PanelError, match="read_not_supported"):
            await client.subscriptions("customer-one")
        assert len(server.calls) == before


async def test_missing_read_advertisement_is_protocol_failure_not_implicit_permission(
    settings, fixture
):
    server = ProposedReads(fixture)
    del server.capabilities["supported_reads"]
    async with PanelClient(settings, transport=httpx.MockTransport(server)) as client:
        with pytest.raises(PanelError, match="protocol_error"):
            await client.access_profiles()
    assert len(server.calls) == 1


@pytest.mark.parametrize(
    "value",
    [
        ["access_profiles.list", "access_profiles.list"],
        ["invalid/operation"],
        [1],
        ["x" * 65],
        ["operation_" + str(index) for index in range(101)],
    ],
    ids=["duplicate", "syntax", "numeric", "long", "oversized"],
)
def test_read_advertisements_are_bounded_and_unambiguous(fixture, value):
    payload = {**fixture["capabilities"], "supported_reads": value}
    with pytest.raises(ValidationError):
        Capabilities.model_validate(payload)


def test_unknown_future_read_names_do_not_grant_known_operations(fixture):
    payload = {**fixture["capabilities"], "supported_reads": ["future_feature.get"]}
    value = Capabilities.model_validate(payload)
    assert value.supported_reads == ("future_feature.get",)
    with pytest.raises(PanelError, match="read_not_supported"):
        value.require_read("access_profiles.get")


async def test_explicit_capability_refresh_removes_prior_cached_permission(settings, fixture):
    server = ProposedReads(fixture)
    async with PanelClient(settings, transport=httpx.MockTransport(server)) as client:
        assert (await client.access_profile("profile-standard")).id == "profile-standard"
        server.capabilities["supported_reads"] = []
        await client.capabilities()
        before = len(server.calls)
        with pytest.raises(PanelError, match="read_not_supported"):
            await client.access_profile("profile-standard")
        assert len(server.calls) == before
