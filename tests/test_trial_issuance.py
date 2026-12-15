"""First trial grants, broad TGID exclusion, concurrency and uncertain native writes."""

import asyncio
from datetime import timedelta

import pytest

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.trials import basis, store
from sui_bot.trials.issuance import TrialIssuance
from sui_bot.trials.models import Phase, TrialUnavailable, has_owner
from tests.native_panel_fixtures import detail
from tests.trial_fixtures import NOW, offer
from tests.trial_fixtures import issuance as issuance


async def test_first_trial_uses_own_duration_and_native_group_period_terms(issuance):
    grant = await issuance.service.issue(100)
    assert grant.phase == Phase.ISSUED
    assert grant.client_id == 20
    assert grant.target.expiry == int(NOW.timestamp()) + 10 * 86400
    assert grant.target.volume == 1000
    assert grant.target.reset_days == 30
    assert grant.target.next_reset == int(NOW.timestamp()) + 30 * 86400
    assert grant.target.name.startswith("sub_")
    assert len(grant.target.name) == 36
    assert len(issuance.panel.writes) == 1
    assert await issuance.service.issue(100) == grant


@pytest.mark.parametrize(
    "desc",
    [
        "TGID=100",
        "TGID=100 TEST",
        "TGID=100 PLAN=unrecognized",
        "TGID=100 PLAN=example",
        "TGID=99 TGID=100",
        "TGID=000100 TEST",
    ],
)
async def test_any_existing_native_tgid_blocks_even_expired_disabled_or_old_trial(issuance, desc):
    issuance.panel.cards = [detail(desc=desc, enable=False, expiry=1)]
    with pytest.raises(TrialUnavailable):
        await issuance.service.issue(100)
    assert issuance.panel.writes == []
    assert await issuance.service.existing(100) is None


@pytest.mark.parametrize("desc", ["", "TGID=1000", "NOT_TGID=100", "TGID=foo", "TGID=١٠٠"])
def test_owner_detection_is_exact_ascii_numeric(desc):
    assert not has_owner(desc, 100)


async def test_unavailable_native_observation_cannot_prove_absence(issuance):
    issuance.panel.failure = PanelError("transport_error")
    with pytest.raises(PanelError):
        await issuance.service.issue(100)
    assert issuance.panel.writes == []
    assert await issuance.service.existing(100) is None


async def test_two_parallel_clicks_reserve_and_create_only_once(issuance):
    first, second = await asyncio.gather(issuance.service.issue(100), issuance.service.issue(100))
    assert first.id == second.id
    assert (await issuance.service.existing(100)).phase == Phase.ISSUED
    assert len(issuance.panel.writes) == 1


async def test_lost_reply_after_native_commit_is_resolved_without_another_save(issuance):
    async def lost():
        raise PanelError("transport_error")

    issuance.panel.after_write = lost
    grant = await issuance.service.issue(100)
    assert grant.phase == Phase.ISSUED
    assert len(issuance.panel.writes) == 1


async def test_crash_after_start_and_commit_recovers_by_read_only_on_restart(issuance):
    async def crash():
        raise asyncio.CancelledError()

    issuance.panel.after_write = crash
    with pytest.raises(asyncio.CancelledError):
        await issuance.service.issue(100)
    assert (await issuance.service.existing(100)).phase == Phase.STARTED
    restarted = TrialIssuance(
        issuance.database, issuance.panel, "primary", lambda actor: actor == 100, clock=lambda: NOW
    )
    assert (await restarted.issue(100)).phase == Phase.ISSUED
    assert len(issuance.panel.writes) == 1


async def test_started_without_matching_client_stays_recovery_and_never_blindly_creates(issuance):
    grant = await issuance.service.prepare(100)
    async with issuance.database.transaction() as connection:
        assert await store.claim(connection, grant)
    assert (await issuance.service.issue(100)).phase == Phase.RECOVERY
    assert (await issuance.service.issue(100)).phase == Phase.RECOVERY
    assert issuance.panel.writes == []


async def test_native_mismatch_cannot_be_announced_as_issued(issuance):
    async def mismatch():
        issuance.panel.cards[0]["volume"] = 9999

    issuance.panel.after_write = mismatch
    assert (await issuance.service.issue(100)).phase == Phase.RECOVERY
    assert (await issuance.service.issue(100)).phase == Phase.RECOVERY
    assert len(issuance.panel.writes) == 1


async def test_missing_native_card_does_not_erase_issuance_history_or_grant_again(issuance):
    original = await issuance.service.issue(100)
    issuance.panel.cards = []
    issuance.clock.now += timedelta(days=100)
    assert await issuance.service.issue(100) == original
    assert len(issuance.panel.writes) == 1


async def test_reserved_intent_survives_restart_without_sending_until_explicit_issue(issuance):
    prepared = await issuance.service.prepare(100)
    assert prepared.phase == Phase.RESERVED
    assert issuance.panel.writes == []
    restarted = TrialIssuance(
        issuance.database, issuance.panel, "primary", lambda actor: actor == 100, clock=lambda: NOW
    )
    assert (await restarted.issue(100)).id == prepared.id
    assert len(issuance.panel.writes) == 1


async def test_settings_change_refreshes_only_unstarted_intent_before_explicit_issue(issuance):
    original = await issuance.service.prepare(100)
    async with issuance.database.transaction() as connection:
        await connection.execute("UPDATE trial_settings SET duration_days=11,revision=revision+1")
    issued = await issuance.service.issue(100)
    assert issued.phase == Phase.ISSUED
    assert issued.id == original.id
    assert issued.target.name == original.target.name
    assert issued.target.expiry == int(NOW.timestamp()) + 11 * 86400
    assert len(issuance.panel.writes) == 1
    assert issuance.panel.writes[0] == issued.target


async def test_expired_unstarted_intent_refreshes_own_duration_without_another_identity(issuance):
    original = await issuance.service.prepare(100)
    issuance.clock.now += timedelta(days=11)
    issued = await issuance.service.issue(100)
    assert issued.id == original.id
    assert issued.target.name == original.target.name
    assert issued.target.expiry == int(issuance.clock.now.timestamp()) + 10 * 86400
    assert len(issuance.panel.writes) == 1


async def test_unstarted_intent_uses_new_cheapest_basis_before_first_native_write(issuance):
    original = await issuance.service.prepare(100)
    await offer(issuance.database, "cheaper", price=5000)
    async with issuance.database.transaction() as connection:
        await connection.execute(
            "UPDATE catalog_periods SET quota_bytes=500,reset_days=2 WHERE offer_key='cheaper'"
        )
    issued = await issuance.service.issue(100)
    assert issued.id == original.id
    assert issued.target.volume == 500
    assert issued.target.reset_days == 2
    assert len(issuance.panel.writes) == 1


async def test_stale_claim_cannot_send_a_target_replaced_by_a_sibling(issuance):
    original = await issuance.service.prepare(100)
    target = original.target.model_copy(update={"expiry": original.target.expiry + 1})
    async with issuance.database.transaction() as connection:
        refreshed = await store.refresh_reserved(connection, original, target, original.source)
        assert refreshed is not None
        assert not await store.claim(connection, original)
        assert await store.claim(connection, refreshed)
    assert issuance.panel.writes == []


async def test_started_intent_target_is_immutable_even_if_no_client_is_observed(issuance):
    original = await issuance.service.prepare(100)
    async with issuance.database.transaction() as connection:
        assert await store.claim(connection, original)
        target = original.target.model_copy(update={"expiry": original.target.expiry + 1})
        assert await store.refresh_reserved(connection, original, target, original.source) is None
    current = await issuance.service.existing(100)
    assert current.phase == Phase.STARTED
    assert current.target == original.target
    assert issuance.panel.writes == []


async def test_disabled_trial_and_revoked_actor_cannot_start_new_native_request(issuance):
    issuance.clock.allowed = False
    with pytest.raises(TrialUnavailable):
        await issuance.service.issue(100)
    issuance.clock.allowed = True
    async with issuance.database.transaction() as connection:
        await connection.execute("UPDATE feature_flags SET enabled=0 WHERE key='trial'")
    with pytest.raises(TrialUnavailable):
        await issuance.service.issue(100)
    assert issuance.panel.writes == []


async def test_empty_or_local_only_group_does_not_fabricate_protocol_credentials(issuance):
    issuance.panel.group = issuance.panel.group.model_copy(update={"node_ids": ()})
    with pytest.raises(TrialUnavailable):
        await issuance.service.issue(100)
    assert issuance.panel.writes == []


async def test_basis_compares_absolute_price_then_catalog_order_not_price_per_day(issuance):
    await offer(issuance.database, "longer", price=20000, days=365)
    await offer(issuance.database, "cheaper", price=5000, days=1, position=5)
    await offer(issuance.database, "first_tie", price=5000, position=1)
    async with issuance.database.connect() as connection:
        selected = await basis.select(connection, "primary")
    assert selected.offer.key == "first_tie"
    assert selected.period.terms.price_minor == 5000


async def test_invalid_cheapest_mapping_does_not_silently_issue_another_tariff(issuance):
    await offer(issuance.database, "cheaper", price=5000)
    async with issuance.database.transaction() as connection:
        await connection.execute(
            "DELETE FROM catalog_native_group_bindings WHERE offer_key='cheaper'"
        )
    with pytest.raises(TrialUnavailable):
        await issuance.service.issue(100)
    assert issuance.panel.writes == []


async def test_no_public_period_means_no_trial(issuance):
    async with issuance.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET state='hidden'")
    with pytest.raises(TrialUnavailable):
        await issuance.service.issue(100)
    assert issuance.panel.writes == []
