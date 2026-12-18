"""Current marker ownership and genuine new grants; no access writes or legacy adoption."""

from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.reminders.models import Kind, Policy, Stage
from sui_bot.reminders.reading import ReminderSource
from sui_bot.subscriptions.catalog import CatalogChanged
from sui_bot.trials.reading import TrialReads
from tests.native_panel_fixtures import detail
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


def source(issuance):
    return ReminderSource(
        issuance.panel,
        CatalogMarkers(issuance.database),
        TrialReads(issuance.database, issuance.panel, "primary"),
    )


async def test_manual_paid_is_equal_to_bought_and_unknown_desc_or_old_test_is_excluded(issuance):
    expiry = int(NOW.timestamp()) + 100
    issuance.panel.cards = [
        detail(expiry=expiry, enable=False, volume=10, up=100),
        detail(id=11, expiry=expiry, desc="MANUAL=1 TGID=101 PLAN=example"),
        detail(id=12, expiry=expiry, desc="TGID=102 PLAN=unrecognized"),
        detail(id=13, expiry=expiry, desc="TGID=103"),
        detail(id=14, expiry=expiry, desc="TGID=104 PLAN=example TEST"),
        detail(id=15, expiry=expiry, desc=""),
    ]
    issuance.panel.cards[0]["desc"] = "TGID=100 PLAN=example"
    issuance.panel.clients = AsyncMock(wraps=issuance.panel.clients)
    observation = await source(issuance).observe(now=NOW)
    assert [row.telegram_id for row in observation.targets] == [100, 101]
    assert observation.paid_owners == frozenset({100, 101})
    assert len(observation.candidates(Policy())) == 2
    assert issuance.panel.clients.await_count == 1
    assert issuance.panel.writes == []


async def test_only_issued_current_new_trial_is_recognized_from_same_native_observation(issuance):
    grant = await issuance.service.issue(100)
    issuance.panel.clients = AsyncMock(wraps=issuance.panel.clients)
    observer = source(issuance)
    observed = NOW + timedelta(days=9)
    observation = await observer.observe(now=observed)
    assert len(observation.targets) == 1
    assert observation.targets[0].client_id == grant.client_id
    assert observation.targets[0].kind == Kind.TRIAL
    assert observation.targets[0].tariff == ""
    assert observation.candidates(Policy())[0].stage == Stage.THIRD
    assert issuance.panel.clients.await_count == 1
    assert len(issuance.panel.writes) == 1  # Fixture issuance only, no reminder mutation.
    issuance.panel.cards[0]["desc"] = "TGID=101 PLAN=trial TEST"
    assert (await observer.observe(now=observed)).targets == ()


@pytest.mark.parametrize("expiry", [0, -1, int((NOW + timedelta(days=365)).timestamp())])
async def test_disabled_unlimited_or_unexpired_paid_suppresses_trial_regardless_of_quota(
    issuance, expiry
):
    await issuance.service.issue(100)
    issuance.panel.cards.append(
        detail(
            id=11,
            desc="TGID=100 PLAN=example",
            expiry=expiry,
            enable=False,
            volume=1,
            up=20,
            down=20,
        )
    )
    observer = source(issuance)
    observation = await observer.observe(now=NOW + timedelta(days=9))
    assert not any(row.target.kind == Kind.TRIAL for row in observation.candidates(Policy()))
    observation = await observer.observe(now=NOW + timedelta(days=10))
    trial = next(row for row in observation.candidates(Policy()) if row.target.kind == Kind.TRIAL)
    assert trial.informational
    assert trial.stage == Stage.EXPIRED


async def test_expired_or_unrecognized_paid_does_not_suppress_new_trial(issuance):
    await issuance.service.issue(100)
    issuance.panel.cards.extend(
        [
            detail(id=11, desc="TGID=100 PLAN=example", expiry=1),
            detail(id=12, desc="TGID=100 PLAN=unknown", expiry=0),
        ]
    )
    observation = await source(issuance).observe(now=NOW + timedelta(days=9))
    trial = next(row for row in observation.candidates(Policy()) if row.target.kind == Kind.TRIAL)
    assert not trial.informational


async def test_real_empty_history_does_not_adopt_old_test(issuance):
    issuance.panel.cards = [detail(desc="TGID=100 PLAN=trial TEST", expiry=1)]
    assert (await source(issuance).observe(now=NOW)).targets == ()


async def test_panel_failure_is_not_an_empty_queue_and_no_native_write_occurs(issuance):
    issuance.panel.failure = PanelError("transport_error")
    observer = source(issuance)
    with pytest.raises(PanelError):
        await observer.observe(now=NOW)
    assert issuance.panel.writes == []


async def test_duplicate_native_identity_is_a_failed_observation(issuance):
    issuance.panel.cards = [detail(), detail()]
    observer = source(issuance)
    with pytest.raises(PanelError, match="client_identity_conflict"):
        await observer.observe(now=NOW)


async def test_invalid_native_fact_is_not_guessed_as_unlimited(issuance):
    issuance.panel.cards = [detail(expiry="invalid")]
    observer = source(issuance)
    with pytest.raises(ValidationError):
        await observer.observe(now=NOW)


@pytest.mark.parametrize("changed", ["catalog", "grant"])
async def test_changed_bot_basis_is_unavailable_instead_of_a_mixed_snapshot(issuance, changed):
    observer = source(issuance)
    if changed == "catalog":
        plans = await observer.plans.read()
        observer.plans.read = AsyncMock(side_effect=[plans, ()])
    else:
        grant = await issuance.service.issue(100)
        observer.trials.current_grants = AsyncMock(side_effect=[(grant,), ()])
    with pytest.raises(CatalogChanged):
        await observer.observe(now=NOW)


async def test_trial_reminder_survives_removal_of_the_original_offer(issuance):
    grant = await issuance.service.issue(100)
    observer = source(issuance)
    observer.plans.read = AsyncMock(return_value=())
    observation = await observer.observe(now=NOW + timedelta(days=9))
    (target,) = observation.targets
    assert target.client_id == grant.client_id
    assert target.kind == Kind.TRIAL
    assert target.tariff == ""
    (candidate,) = observation.candidates(Policy())
    assert candidate.stage == Stage.THIRD
