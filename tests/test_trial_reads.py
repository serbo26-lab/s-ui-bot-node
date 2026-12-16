"""New trial history authorizes current native reads without adopting old TEST clients."""

from datetime import timedelta

import pytest

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.subscriptions.catalog import CustomerSubscriptions
from sui_bot.subscriptions.reading import SubscriptionUnavailable
from sui_bot.trials.models import TrialUnavailable
from sui_bot.trials.reading import TrialReads
from tests.native_panel_fixtures import detail
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


def reader(issuance):
    return TrialReads(issuance.database, issuance.panel, "primary")


async def test_real_empty_new_grant_history_excludes_old_test_without_panel_population_guess(
    issuance,
):
    issuance.panel.cards = [detail(desc="TGID=100 PLAN=trial TEST")]
    reads = reader(issuance)
    assert await reads.list(100) == ()
    assert await reads.active_ids(now=NOW) == ()
    with pytest.raises(SubscriptionUnavailable):
        await reads.get(100, 10)


async def test_new_trial_shares_owned_card_and_actual_native_enable_expiry(issuance):
    grant = await issuance.service.issue(100)
    reads = reader(issuance)
    service = CustomerSubscriptions(issuance.panel, CatalogMarkers(issuance.database), reads)
    card = await service.read(100)
    assert card.is_trial
    assert card.access.client.id == grant.client_id
    assert card.total == 1
    assert (await reads.get(100, 20)).offer_title == "Synthetic example"
    assert await reads.active_ids(now=NOW) == (100,)
    issuance.panel.cards[0]["enable"] = False
    assert await reads.active_ids(now=NOW) == ()
    issuance.panel.cards[0]["enable"] = True
    assert await reads.active_ids(now=NOW + timedelta(days=11)) == ()


@pytest.mark.parametrize(
    "field,value",
    [
        ("desc", "TGID=101 PLAN=trial TEST"),
        ("desc", "TGID=100 PLAN=paid"),
        ("name", "another-identity"),
    ],
)
async def test_current_owner_name_and_trial_type_are_rechecked_before_card(issuance, field, value):
    await issuance.service.issue(100)
    issuance.panel.cards[0][field] = value
    reads = reader(issuance)
    assert await reads.list(100) == ()
    assert await reads.active_ids(now=NOW) == ()
    with pytest.raises(SubscriptionUnavailable):
        await reads.get(100, 20)


async def test_native_failure_for_existing_trial_is_not_a_fake_empty_population(issuance):
    await issuance.service.issue(100)
    issuance.panel.failure = PanelError("transport_error")
    reads = reader(issuance)
    with pytest.raises(PanelError):
        await reads.active_ids(now=NOW)
    with pytest.raises(PanelError):
        await reads.list(100)


async def test_another_actor_cannot_read_new_trial_by_known_client_id(issuance):
    await issuance.service.issue(100)
    reads = reader(issuance)
    with pytest.raises(SubscriptionUnavailable):
        await reads.get(101, 20)


async def test_no_current_native_card_is_not_an_active_trial(issuance):
    await issuance.service.issue(100)
    issuance.panel.cards = []
    reads = reader(issuance)
    assert await reads.list(100) == ()
    assert await reads.active_ids(now=NOW) == ()


@pytest.mark.parametrize("panel_key", ["primary", "another_panel"])
async def test_latest_pending_attempt_does_not_resurrect_a_previous_issued_grant(
    issuance, panel_key
):
    grant = await issuance.service.issue(100)
    async with issuance.database.transaction() as connection:
        await connection.execute(
            "INSERT INTO trial_grants(id,telegram_id,panel_key,phase,target_json,source_json,"
            "client_id,created_at,sequence) SELECT ?,telegram_id,?,'reserved',target_json,"
            "source_json,NULL,created_at,sequence+1 FROM trial_grants WHERE id=?",
            ("f" * 32, panel_key, grant.id),
        )
    reads = reader(issuance)
    if panel_key == "primary":
        assert await reads.current_grants() == ()
        assert await reads.active_ids(now=NOW) == ()
    else:
        with pytest.raises(TrialUnavailable):
            await reads.current_grants()
