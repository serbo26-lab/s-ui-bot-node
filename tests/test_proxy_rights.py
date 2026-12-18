"""A disabled but unexpired managed term still grants proxy catalog access."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sui_bot.catalog.markers.models import Plan
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.subscriptions.catalog import CatalogChanged
from sui_bot.telegram_proxies.access import ProxyRights
from sui_bot.telegram_proxies.models import ProxyUnavailable
from sui_bot.trials.models import Phase
from tests.native_panel_fixtures import summary
from tests.test_native_subscription_reads import Panel

NOW = datetime(2026, 1, 1, tzinfo=UTC)
PLANS = (Plan("sample_demo", "sample", "Example"),)


def components(cards=(), grants=()):
    panel = Panel(list(cards))
    plans = SimpleNamespace(read=AsyncMock(return_value=PLANS))
    trials = SimpleNamespace(current_grants=AsyncMock(return_value=grants))
    return ProxyRights(panel, plans, trials), panel, plans, trials


@pytest.mark.parametrize(
    "expiry,expected",
    [
        (0, True),
        (-30, True),
        (int(NOW.timestamp()) + 1, True),
        (int(NOW.timestamp()), False),
        (1, False),
    ],
)
async def test_paid_access_ignores_enable_and_double_vpn_traffic_but_not_expiry(expiry, expected):
    source, panel, _, _ = components(
        [
            summary(
                id=1,
                desc="TGID=42 PLAN=sample_demo",
                enable=False,
                expiry=expiry,
                volume=1,
                up=100,
                down=100,
            )
        ]
    )
    assert (await source.read(42, now=NOW)).paid == expected
    assert panel.calls == ["list"]


async def test_old_test_unknown_owner_and_unrecognized_manual_access_do_not_grant_proxy_rights():
    source, _, _, _ = components(
        [
            summary(id=1, desc="TGID=42 PLAN=sample_demo TEST"),
            summary(id=2, desc="TGID=42 PLAN=unknown"),
            summary(id=3, desc="TGID=43 PLAN=sample_demo"),
            summary(id=4, desc=""),
        ]
    )
    rights = await source.read(42, now=NOW)
    assert not rights.paid
    assert not rights.trial


async def test_only_exact_genuine_new_trial_identity_counts_even_when_disabled():
    client = summary(id=7, name="example-trial", desc="new-trial-marker", enable=False)
    grant = SimpleNamespace(
        phase=Phase.ISSUED,
        telegram_id=42,
        client_id=7,
        native_created_at=client["createdAt"],
        target=SimpleNamespace(name=client["name"], desc=client["desc"]),
    )
    source, _, _, _ = components([client], (grant,))
    assert (await source.read(42, now=NOW)).trial
    grant.target = SimpleNamespace(name="another-trial", desc=client["desc"])
    assert not (await source.read(42, now=NOW)).trial


@pytest.mark.parametrize("kind", ["plans", "grants", "panel"])
async def test_unavailable_or_changed_basis_cannot_return_reliable_rights(kind):
    source, panel, plans, trials = components()
    if kind == "plans":
        plans.read.side_effect = [PLANS, ()]
    elif kind == "grants":
        trials.current_grants.side_effect = [(), ("changed",)]
    else:
        panel.clients = AsyncMock(side_effect=PanelError("unavailable"))
    with pytest.raises((CatalogChanged, PanelError)):
        await source.read(42, now=NOW)


async def test_missing_native_source_and_invalid_actor_stop_before_io():
    source, panel, _, _ = components()
    with pytest.raises(ValueError):
        await source.read(False, now=NOW)
    source.panel = None
    with pytest.raises(ProxyUnavailable):
        await source.read(42, now=NOW)
    assert panel.calls == []
