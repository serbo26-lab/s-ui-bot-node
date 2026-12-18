"""Source estimates use current enabled access, native markers and genuine new grants."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sui_bot.external_sources.impact import AudienceReads, Candidate, estimate
from sui_bot.external_sources.models import SourceUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.subscriptions.catalog import CatalogChanged
from sui_bot.trials.models import Phase
from tests.native_panel_fixtures import summary
from tests.test_external_source_catalog import assigned
from tests.test_external_source_input import VLESS
from tests.test_native_subscription_reads import Panel
from tests.test_proxy_rights import NOW, PLANS


def components(cards=(), grants=()):
    panel = Panel(list(cards))
    plans = SimpleNamespace(read=AsyncMock(return_value=PLANS))
    trials = SimpleNamespace(current_grants=AsyncMock(return_value=grants))
    return AudienceReads(panel, plans, trials), panel, plans, trials


async def test_enabled_paid_access_accepts_exhausted_double_vpn_and_compatible_manual_marker():
    source, panel, _, _ = components(
        [
            summary(id=1, volume=1, up=100, down=100),
            summary(id=2, enable=False),
            summary(id=3, expiry=int(NOW.timestamp())),
            summary(id=4, desc=""),
            summary(id=5, desc="TGID=100 PLAN=unknown"),
            summary(id=6, desc="TGID=100 PLAN=sample_demo TEST"),
        ]
    )
    assert await source.read(now=NOW) == (Candidate(1, "sample"),)
    assert panel.calls == ["list"]


async def test_genuine_trial_identity_is_required_and_disabled_or_reassigned_trial_is_excluded():
    client = summary(id=7, name="example-trial", desc="new-trial-marker")
    grant = SimpleNamespace(
        phase=Phase.ISSUED,
        client_id=7,
        native_created_at=client["createdAt"],
        target=SimpleNamespace(name=client["name"], desc=client["desc"]),
    )
    source, panel, _, _ = components([client], (grant,))
    assert await source.read(now=NOW) == (Candidate(7, trial=True),)
    panel.summaries = (panel.summaries[0].model_copy(update={"enable": False}),)
    assert await source.read(now=NOW) == ()
    panel.summaries = (
        panel.summaries[0].model_copy(update={"enable": True, "desc": "different-marker"}),
    )
    assert await source.read(now=NOW) == ()


@pytest.mark.parametrize("kind", ["panel", "plans", "grants"])
async def test_failed_or_changed_observation_never_becomes_a_successful_zero(kind):
    source, panel, plans, trials = components([summary()])
    if kind == "panel":
        panel.clients = AsyncMock(side_effect=PanelError("transport_error"))
        with pytest.raises(PanelError):
            await source.read(now=NOW)
    else:
        if kind == "plans":
            plans.read.side_effect = [PLANS, ()]
        else:
            trials.current_grants.side_effect = [(), (object(),)]
        with pytest.raises(CatalogChanged):
            await source.read(now=NOW)


async def test_missing_native_configuration_is_unavailable():
    audience = AudienceReads(None, None, None)
    with pytest.raises(SourceUnavailable):
        await audience.read(now=NOW)


def test_coverage_is_subscription_count_and_uses_union_of_old_and_new_assignments():
    before = assigned((VLESS,), offer_keys=("old",))
    after = assigned((VLESS,), offer_keys=("new",), trial=True)
    population = (
        Candidate(1, "old"),
        Candidate(2, "new"),
        Candidate(3, "new"),
        Candidate(4, trial=True),
        Candidate(5, "other"),
    )
    assert estimate(population, before, after) == 4
    assert estimate(population, before, None) == 1
    assert estimate(population, None, after.model_copy(update={"enabled": False})) == 0
