"""Preserve the four agreed populations without silently excluding delivery warnings."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sui_bot.broadcasts.audiences import Audience, BroadcastAudience
from sui_bot.catalog.markers.models import Plan
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.users.access import AccessUnavailable, ActiveAccessSource
from sui_bot.users.availability import KnownRecipient
from tests.native_panel_fixtures import summary
from tests.test_native_subscription_reads import Panel

NOW = datetime(2026, 1, 1, tzinfo=UTC)
PLANS = (Plan("sample_demo", "sample", "Example"),)


def components():
    panel = Panel(
        [
            summary(id=identifier, desc=f"TGID={identifier} PLAN=sample_demo")
            for identifier in (1, 2, 4, 10)
        ]
        + [summary(id=6, desc="TGID=6 PLAN=sample_demo", enable=False)]
    )
    plans = SimpleNamespace(read=AsyncMock(return_value=PLANS))
    trials = SimpleNamespace(active_ids=AsyncMock(return_value=(1, 3, 4, 4)))
    known = SimpleNamespace(
        read=AsyncMock(
            return_value=tuple(
                KnownRecipient(identifier, identifier in {2, 4, 6}) for identifier in range(1, 7)
            )
        )
    )
    access = ActiveAccessSource(panel, plans, trials)
    return BroadcastAudience(access, known, lambda actor: actor == 1), panel, plans, trials, known


@pytest.mark.parametrize(
    ("kind", "recipients", "warning", "excluded"),
    [
        (Audience.PAID, (2, 4, 10), 2, 0),
        (Audience.TRIAL, (3, 4), 1, 0),
        (Audience.ACCESS, (2, 3, 4, 10), 2, 0),
        (Audience.KNOWN, (3, 5), 0, 3),
    ],
)
async def test_agreed_audiences_deduplicate_and_distinguish_warning_from_exclusion(
    kind, recipients, warning, excluded
):
    source, panel, plans, trials, _ = components()
    observed = await source.observe(kind, now=NOW)
    assert observed.recipients == recipients
    assert observed.unreachable_warning == warning
    assert observed.excluded_unreachable == excluded
    assert observed.excluded_administrators == 1
    if kind == Audience.KNOWN:
        assert panel.calls == []
        plans.read.assert_not_awaited()
        trials.active_ids.assert_not_awaited()
    elif kind == Audience.PAID:
        trials.active_ids.assert_not_awaited()
    elif kind == Audience.TRIAL:
        assert panel.calls == []
        plans.read.assert_not_awaited()


async def test_missing_unused_access_service_does_not_disable_an_independent_audience():
    source, panel, plans, trials, _ = components()
    source.access = ActiveAccessSource(panel, plans, None)
    assert (await source.observe(Audience.PAID, now=NOW)).recipients == (2, 4, 10)
    source.access = ActiveAccessSource(None, plans, trials)
    plans.read.reset_mock()
    assert (await source.observe(Audience.TRIAL, now=NOW)).recipients == (3, 4)
    plans.read.assert_not_awaited()


@pytest.mark.parametrize("missing", ["panel", "trials"])
async def test_union_requires_both_observations_instead_of_returning_partial_recipients(missing):
    source, panel, plans, trials, _ = components()
    source.access = ActiveAccessSource(
        None if missing == "panel" else panel, plans, None if missing == "trials" else trials
    )
    with pytest.raises(AccessUnavailable):
        await source.observe(Audience.ACCESS, now=NOW)


@pytest.mark.parametrize("failure", ["known", "native", "trial"])
async def test_failed_population_read_never_becomes_a_successful_empty_audience(failure):
    source, panel, _, trials, known = components()
    if failure == "known":
        known.read.side_effect = PanelError("unavailable")
    elif failure == "native":
        panel.clients = AsyncMock(side_effect=PanelError("unavailable"))
    else:
        trials.active_ids.side_effect = PanelError("unavailable")
    with pytest.raises(PanelError):
        await source.observe(Audience.ACCESS, now=NOW)


async def test_ambiguous_registry_or_invalid_request_stops_before_native_observation():
    source, panel, _, _, known = components()
    known.read.return_value = (KnownRecipient(2), KnownRecipient(2, True))
    with pytest.raises(ValueError, match="conflicting identities"):
        await source.observe(Audience.ACCESS, now=NOW)
    with pytest.raises(ValueError, match="agreed"):
        await source.observe("all_known", now=NOW)
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError, match="aware"):
        await source.observe(Audience.KNOWN, now=naive)
    assert panel.calls == []
