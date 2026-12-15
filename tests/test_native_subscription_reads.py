"""Current desc authorizes all matching access, including manual and expired clients."""

import httpx
import pytest
from pydantic import ValidationError

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.models import NativeClient, NativeClientSummary
from sui_bot.subscriptions.reading import PaidSubscriptions, SubscriptionUnavailable
from tests.native_panel_fixtures import detail, envelope, summary
from tests.native_panel_fixtures import native_settings as native_settings

PLANS = {"sample_demo": "sample", "hidden_old": "hidden"}


class Panel:
    def __init__(self, clients=None, selected=None):
        self.summaries = tuple(NativeClientSummary.model_validate(row) for row in (clients or []))
        self.selected = NativeClient.model_validate(selected or detail())
        self.calls = []

    async def clients(self):
        self.calls.append("list")
        return self.summaries

    async def client(self, client_id):
        self.calls.append(client_id)
        return self.selected


async def test_all_matching_subscriptions_include_manual_disabled_and_expired_access():
    panel = Panel(
        [
            summary(),
            summary(id=11, desc="MANUAL=1 TGID=100 PLAN=sample_demo"),
            summary(id=12, enable=False, expiry=1, desc="TGID=100 PLAN=hidden_old"),
            summary(id=13, desc="TGID=200 PLAN=sample_demo"),
            summary(id=14, desc=""),
            summary(id=15, desc="TGID=100"),
            summary(id=16, desc="TGID=100 PLAN=test_demo TEST"),
        ]
    )
    service = PaidSubscriptions(panel, PLANS)
    result = await service.list(100)
    assert [value.client.id for value in result] == [10, 11, 12]
    assert result[1].markers.offer_key == "sample"
    assert result[2].markers.offer_key == "hidden"
    assert panel.calls == ["list"]
    assert all("TGID" not in repr(value) for value in result)


async def test_native_wire_to_customer_read_uses_no_registration_or_payment_store(native_settings):
    calls = []

    def handle(request):
        calls.append(request)
        card = detail(desc="MANUAL=1 TGID=100 PLAN=sample_demo")
        return httpx.Response(200, json=envelope({"clients": [card]}))

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as panel:
        result = await PaidSubscriptions(panel, PLANS).get(100, 10)
    assert result.client.id == 10
    assert len(calls) == 1
    assert calls[0].method == "GET"
    assert dict(calls[0].url.params) == {"id": "10"}


@pytest.mark.parametrize(
    "desc", ["TGID=200 PLAN=sample_demo", "TGID=100", "", "TGID=100 PLAN=test_demo TEST"]
)
async def test_old_card_is_revalidated_against_current_owner_and_markers(desc):
    panel = Panel([summary()])
    service = PaidSubscriptions(panel, PLANS)
    assert len(await service.list(100)) == 1
    panel.selected = NativeClient.model_validate(detail(desc=desc))
    with pytest.raises(SubscriptionUnavailable):
        await service.get(100, 10)
    assert panel.calls == ["list", 10]


async def test_unknown_tariff_is_not_guessed_from_current_native_group():
    panel = Panel([summary(desc="TGID=100 PLAN=unknown", group="Example Group")])
    assert await PaidSubscriptions(panel, PLANS).list(100) == ()


async def test_service_rejects_another_native_id_even_if_desc_has_the_requested_owner():
    panel = Panel(selected=detail(id=11))
    service = PaidSubscriptions(panel, PLANS)
    with pytest.raises(PanelError, match="client_identity_conflict"):
        await service.get(100, 10)


async def test_native_duplicate_identity_is_not_silently_removed_by_the_use_case():
    panel = Panel([summary(), summary()])
    service = PaidSubscriptions(panel, PLANS)
    with pytest.raises(PanelError, match="client_identity_conflict"):
        await service.list(100)


async def test_copied_invalid_native_model_is_revalidated_at_the_owner_boundary():
    panel = Panel([summary()])
    panel.selected = panel.selected.model_copy(update={"id": True})
    service = PaidSubscriptions(panel, PLANS)
    with pytest.raises(ValidationError):
        await service.get(100, 10)


@pytest.mark.parametrize("actor", [0, -1, True, "100", 1.0, 2**63])
async def test_invalid_actor_never_reads_native_data(actor):
    panel = Panel()
    service = PaidSubscriptions(panel, PLANS)
    with pytest.raises(ValueError):
        await service.list(actor)
    with pytest.raises(ValueError):
        await service.get(actor, 10)
    assert panel.calls == []


async def test_source_mapping_cannot_change_mid_read_by_mutating_a_callers_dict():
    configured = dict(PLANS)
    service = PaidSubscriptions(Panel(), configured)
    configured.clear()
    assert (await service.get(100, 10)).markers.offer_key == "sample"
