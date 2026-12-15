"""Known identities require complete paid/new-trial observations for Active mode."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from sui_bot.catalog.markers.models import Plan
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.subscriptions.catalog import CatalogChanged
from sui_bot.users.directory import AccessUnavailable, Mode, UserDirectory
from tests.native_panel_fixtures import summary
from tests.test_native_subscription_reads import Panel
from tests.test_user_directory_selection import users as users

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def components(users, cards=()):
    panel = Panel(list(cards))
    plans = SimpleNamespace(
        read=AsyncMock(return_value=(Plan("sample_demo", "sample", "Example"),))
    )
    trials = SimpleNamespace(active_ids=AsyncMock(return_value=()))
    return UserDirectory(users, panel, plans, trials), panel, plans, trials


def card(identifier, **changes):
    return summary(id=identifier, desc=f"TGID={identifier} PLAN=sample_demo", **changes)


async def test_active_is_known_paid_or_new_trial_not_last_seen_or_traffic_volume(users):
    cards = [
        card(1),
        card(2, expiry=1),
        card(3, enable=False),
        card(4),
        card(6, volume=1, up=100, down=200, expiry=int(NOW.timestamp()) + 1),
        card(7, expiry=-30),
        card(8, expiry=int(NOW.timestamp())),
        summary(id=9, desc="TGID=9 PLAN=unknown"),
        summary(id=10, desc="TGID=10 PLAN=sample_demo TEST"),
        card(1000),
    ]
    directory, panel, plans, trials = components(users, cards)
    trials.active_ids.return_value = (4, 5, 5)
    page = await directory.read(now=NOW)
    assert page.total == 5
    assert {row.telegram_id for row in page.customers} == {1, 4, 5, 6, 7}
    assert panel.calls == ["list"]
    assert plans.read.await_count == 2
    trials.active_ids.assert_awaited_once_with(now=NOW)
    assert await users.get(1000) is None


async def test_all_known_remains_available_without_panel_or_trial_services(users):
    directory, _, plans, _ = components(users)
    directory.panel = None
    directory.trials = None
    page = await directory.read(now=NOW, mode=Mode.ALL)
    assert page.total == 25
    assert len(page.customers) == 10
    plans.read.assert_not_awaited()
    found = await directory.read(now=NOW, mode=Mode.ALL, query="@sHaReD")
    assert found.total == 25


@pytest.mark.parametrize("missing", ["panel", "trials"])
async def test_missing_active_source_is_unavailable_not_an_empty_or_paid_only_result(
    users, missing
):
    directory, _, _, _ = components(users, [card(1)])
    setattr(directory, missing, None)
    with pytest.raises(AccessUnavailable):
        await directory.read(now=NOW)


async def test_active_search_intersects_the_same_known_population(users):
    directory, _, _, _ = components(users, [card(1), card(2, enable=False)])
    assert (await directory.read(now=NOW, query="1")).total == 1
    assert (await directory.read(now=NOW, query="2")).total == 0
    assert (await directory.read(now=NOW, query="@SHARED")).total == 1


@pytest.mark.parametrize("source", ["panel", "trials"])
async def test_observation_failure_is_not_converted_to_no_users(users, source):
    directory, panel, _, trials = components(users, [card(1)])
    if source == "panel":
        panel.clients = AsyncMock(side_effect=PanelError("transport_error"))
    else:
        trials.active_ids.side_effect = AccessUnavailable()
    with pytest.raises((PanelError, AccessUnavailable)):
        await directory.read(now=NOW)


async def test_concurrent_marker_change_rejects_mixed_access_observations(users):
    directory, _, plans, _ = components(users, [card(1)])
    plans.read.side_effect = [(Plan("sample_demo", "sample", "Example"),), ()]
    with pytest.raises(CatalogChanged):
        await directory.read(now=NOW)


async def test_duplicate_native_identity_is_a_protocol_failure_not_an_extra_user(users):
    directory, _, _, _ = components(users, [card(1), card(1)])
    with pytest.raises(PanelError, match="client_identity_conflict"):
        await directory.read(now=NOW)


async def test_invalid_new_trial_identity_does_not_manufacture_a_user(users):
    directory, _, _, trials = components(users, [card(1)])
    trials.active_ids.return_value = (False,)
    with pytest.raises(ValidationError):
        await directory.read(now=NOW)


async def test_invalid_mode_or_naive_observation_does_not_start_panel_io(users):
    directory, panel, _, _ = components(users)
    with pytest.raises(ValueError):
        await directory.read(now=NOW, mode="unknown")
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError):
        await directory.read(now=naive, mode=Mode.ALL)
    assert panel.calls == []
