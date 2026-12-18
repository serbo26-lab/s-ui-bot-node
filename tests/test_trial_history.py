"""New completion history qualifies repeats without adopting old trials or guessing absence."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.subscriptions.reading import SubscriptionUnavailable
from sui_bot.trials import store
from sui_bot.trials.history import TrialHistory
from sui_bot.trials.history_store import EndReason, ending
from sui_bot.trials.models import Phase, TrialUnavailable
from sui_bot.trials.reading import TrialReads
from sui_bot.trials.worker import TrialHistoryWorker
from tests.native_panel_fixtures import detail
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


def history(issuance):
    return TrialHistory(issuance.database, issuance.panel, "primary")


async def finish_for(issuance, grant):
    async with issuance.database.connect() as connection:
        return await ending(connection, grant.id)


async def repeats(issuance, *, enabled=True, cooldown=30):
    async with issuance.database.transaction() as connection:
        await connection.execute(
            "UPDATE trial_settings SET repeat_enabled=?,cooldown_days=?,revision=revision+1",
            (enabled, cooldown),
        )


async def test_empty_new_history_does_not_observe_or_import_existing_old_test(issuance):
    issuance.panel.cards = [detail(desc="TGID=100 PLAN=trial TEST")]
    issuance.panel.clients = AsyncMock(side_effect=RuntimeError("Must not read old trials"))
    assert await history(issuance).observe(now=NOW) == 0
    issuance.panel.clients.assert_not_awaited()
    assert await issuance.service.existing(100) is None


async def test_native_expiry_records_exact_finish_once_without_changing_client(issuance):
    grant = await issuance.service.issue(100)
    await history(issuance).observe(now=NOW + timedelta(days=9))
    assert await finish_for(issuance, grant) is None
    await history(issuance).observe(now=NOW + timedelta(days=11))
    value = await finish_for(issuance, grant)
    assert value.finished_at == NOW + timedelta(days=10)
    assert value.reason == EndReason.EXPIRY
    await history(issuance).observe(now=NOW + timedelta(days=12))
    assert await finish_for(issuance, grant) == value
    assert len(issuance.panel.writes) == 1
    assert issuance.panel.cards[0]["enable"]


async def test_disabled_before_expiry_is_not_fabricated_completion(issuance):
    grant = await issuance.service.issue(100)
    issuance.panel.cards[0]["enable"] = False
    await history(issuance).observe(now=NOW + timedelta(days=1))
    assert await finish_for(issuance, grant) is None


async def test_unknown_external_delete_uses_observed_time_not_frozen_expiry(issuance):
    grant = await issuance.service.issue(100)
    issuance.panel.cards = []
    observed = NOW + timedelta(days=20)
    await history(issuance).observe(now=observed)
    value = await finish_for(issuance, grant)
    assert value.finished_at == observed
    assert value.reason == EndReason.ABSENCE
    assert len(issuance.panel.writes) == 1


async def test_failed_or_unknown_mutation_never_becomes_a_completed_trial_from_absence(issuance):
    grant = await issuance.service.prepare(100)
    async with issuance.database.transaction() as connection:
        assert await store.claim(connection, grant)
    await history(issuance).observe(now=NOW + timedelta(days=50))
    assert await finish_for(issuance, grant) is None
    assert (await issuance.service.existing(100)).phase == Phase.STARTED
    assert issuance.panel.writes == []


async def test_panel_error_records_no_completion_and_is_not_false_empty_data(issuance):
    grant = await issuance.service.issue(100)
    issuance.panel.failure = PanelError("transport_error")
    observer = history(issuance)
    observed = NOW + timedelta(days=50)
    with pytest.raises(PanelError):
        await observer.observe(now=observed)
    assert await finish_for(issuance, grant) is None


async def test_matching_manual_paid_conversion_is_observed_without_payment_provenance(issuance):
    grant = await issuance.service.issue(100)
    await CatalogMarkers(issuance.database).add("sample", "example")
    issuance.panel.cards[0]["desc"] = "TGID=100 PLAN=sample"
    observed = NOW + timedelta(days=2)
    await history(issuance).observe(now=observed)
    value = await finish_for(issuance, grant)
    assert value.reason == EndReason.PAID
    assert value.finished_at == observed
    assert len(issuance.panel.writes) == 1


async def test_history_is_not_enough_until_repeat_flag_and_current_cooldown_allow_it(issuance):
    grant = await issuance.service.issue(100)
    await history(issuance).observe(now=NOW + timedelta(days=11))
    issuance.panel.cards = []
    issuance.clock.now = NOW + timedelta(days=40)
    assert not await issuance.service.available(100)
    await repeats(issuance)
    issuance.clock.now -= timedelta(microseconds=1)
    assert not await issuance.service.available(100)
    issuance.clock.now += timedelta(microseconds=1)
    assert await issuance.service.available(100)
    assert await issuance.service.existing(100) == grant


async def test_repeat_requires_absence_of_any_current_tgid_client(issuance):
    await issuance.service.issue(100)
    await history(issuance).observe(now=NOW + timedelta(days=11))
    await repeats(issuance, cooldown=0)
    issuance.clock.now = NOW + timedelta(days=11)
    issuance.panel.cards = [detail(desc="TGID=100 PLAN=unknown", enable=False, expiry=1)]
    assert not await issuance.service.available(100)
    assert len(issuance.panel.writes) == 1


async def test_second_grant_keeps_old_history_and_old_native_card_is_not_adopted(issuance):
    original = await issuance.service.issue(100)
    await history(issuance).observe(now=NOW + timedelta(days=11))
    await repeats(issuance)
    issuance.panel.cards = []
    issuance.clock.now = NOW + timedelta(days=40)
    second = await issuance.service.issue(100)
    assert second.phase == Phase.ISSUED
    assert second.id != original.id
    assert second.sequence > original.sequence
    assert second.target.name != original.target.name
    assert second.target.expiry == int(issuance.clock.now.timestamp()) + 10 * 86400
    assert await finish_for(issuance, original) is not None
    reads = TrialReads(issuance.database, issuance.panel, "primary")
    assert await reads.active_ids(now=issuance.clock.now) == (100,)
    with pytest.raises(SubscriptionUnavailable):
        await reads.get(100, original.client_id)


async def test_zero_cooldown_same_timestamp_still_selects_newest_grant_by_sequence(issuance):
    original = await issuance.service.issue(100)
    issuance.panel.cards = []
    await history(issuance).observe(now=NOW)
    await repeats(issuance, cooldown=0)
    second = await issuance.service.issue(100)
    assert original.created_at == second.created_at
    assert (await issuance.service.existing(100)).id == second.id
    assert second.sequence == original.sequence + 1


async def test_disabled_repeat_after_reservation_stops_old_confirmation_before_native_save(
    issuance,
):
    await issuance.service.issue(100)
    issuance.panel.cards = []
    await history(issuance).observe(now=NOW)
    await repeats(issuance, cooldown=0)
    prepared = await issuance.service.prepare(100)
    assert prepared.phase == Phase.RESERVED
    await repeats(issuance, enabled=False, cooldown=0)
    assert not await issuance.service.available(100)
    with pytest.raises(TrialUnavailable):
        await issuance.service.issue(100)
    assert len(issuance.panel.writes) == 1


async def test_history_worker_retains_page_position_using_shared_lifecycle():
    observer = SimpleNamespace(observe=AsyncMock(side_effect=[4, 0]))
    worker = TrialHistoryWorker(observer, clock=lambda: NOW)
    assert worker.task is None
    await worker.observe()
    assert worker.position == 4
    observer.observe.assert_awaited_with(now=NOW, after=0)
    await worker.observe()
    assert worker.position == 0
    observer.observe.assert_awaited_with(now=NOW, after=4)


async def test_two_parallel_repeat_requests_create_only_one_new_native_client(issuance):
    original = await issuance.service.issue(100)
    issuance.panel.cards = []
    await history(issuance).observe(now=NOW)
    await repeats(issuance, cooldown=0)
    first, second = await asyncio.gather(issuance.service.issue(100), issuance.service.issue(100))
    assert first.id == second.id
    assert first.id != original.id
    assert (await issuance.service.existing(100)).phase == Phase.ISSUED
    assert len(issuance.panel.writes) == 2


async def test_completed_history_and_repeat_policy_survive_service_restart(issuance):
    original = await issuance.service.issue(100)
    issuance.panel.cards = []
    await history(issuance).observe(now=NOW)
    await repeats(issuance, cooldown=0)
    restarted = type(issuance.service)(
        issuance.database,
        issuance.panel,
        "primary",
        lambda actor: actor == 100,
        clock=lambda: NOW,
    )
    assert await restarted.available(100)
    repeated = await restarted.issue(100)
    assert repeated.id != original.id
    assert await finish_for(issuance, original) is not None
    assert len(issuance.panel.writes) == 2
