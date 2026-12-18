"""Neither an old TEST row nor a recreated client is an issued trial identity."""

from datetime import timedelta
from unittest.mock import AsyncMock

import pytest

from sui_bot.catalog.binding.maintenance import Maintenance
from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.external_sources.application import ApplySources
from sui_bot.external_sources.impact import AudienceReads
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.checkout.models import PurchaseUnavailable
from sui_bot.orders.checkout.native import NativeAdmission
from sui_bot.reminders.reading import ReminderSource
from sui_bot.storage.database import Database
from sui_bot.subscriptions.catalog import CustomerSubscriptions
from sui_bot.subscriptions.reading import SubscriptionUnavailable
from sui_bot.telegram_proxies.access import ProxyRights
from sui_bot.trials.history import TrialHistory
from sui_bot.trials.history_store import ending
from sui_bot.trials.models import Phase
from sui_bot.trials.reading import TrialReads
from tests.test_catalog_publication import catalog as catalog
from tests.test_catalog_transfers import configure, phases
from tests.test_commercial_runtime import runtime
from tests.test_external_source_catalog import assigned, input_value
from tests.test_external_source_input import VLESS
from tests.test_native_paid_application import fund
from tests.test_purchase_checkout import checkout as checkout
from tests.test_purchase_checkout import proposal
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


async def identity(db):
    async with (
        db.connect() as conn,
        conn.execute("SELECT customer_ref FROM customers WHERE telegram_id=100") as cur,
    ):
        return (await cur.fetchone())[0]


@pytest.mark.parametrize("change", ["replaced", "unproven"])
async def test_trial_reads_and_eligibility_require_the_issued_native_identity(issuance, change):
    grant = await issuance.service.issue(100)
    db, panel = Database(issuance.database.path), issuance.panel
    plans = CatalogMarkers(db)
    reads = TrialReads(db, panel, "primary")
    subscriptions = CustomerSubscriptions(panel, plans, reads, urls=panel)
    admission = NativeAdmission(db, panel, "primary")
    reference = await identity(db)
    assert grant.native_created_at == panel.cards[0]["createdAt"]
    assert (await subscriptions.read(100, 20)).urls
    assert await admission.observe_trial(reference, "primary")
    if change == "replaced":
        panel.cards[0]["createdAt"] += 1
    else:
        async with db.transaction() as conn:
            await conn.execute("DELETE FROM issued_trial_identity WHERE grant_id=?", (grant.id,))
    panel.subscription_base = AsyncMock(side_effect=AssertionError("Unverified trial URL"))
    assert await reads.list(100) == ()
    assert await reads.active_ids(now=NOW) == ()
    with pytest.raises(SubscriptionUnavailable):
        await reads.get(100, 20)
    with pytest.raises(SubscriptionUnavailable):
        await subscriptions.read(100, 20)
    assert await subscriptions.read(100) is None
    with pytest.raises(PurchaseUnavailable):
        await admission.observe_trial(reference, "primary")
    assert not (await ProxyRights(panel, plans, reads).read(100, now=NOW)).trial
    assert await AudienceReads(panel, plans, reads).read(now=NOW) == ()
    assert (await ReminderSource(panel, plans, reads).observe(now=NOW)).targets == ()
    assert len(panel.writes) == 1


async def test_replacement_between_listing_and_detail_returns_no_card(issuance):
    await issuance.service.issue(100)
    db, panel = issuance.database, issuance.panel
    card = await panel.client(20)
    panel.client = AsyncMock(
        return_value=card.model_copy(update={"created_at": card.created_at + 1})
    )
    reads = TrialReads(db, panel, "primary")
    subscriptions = CustomerSubscriptions(panel, CatalogMarkers(db), reads, urls=panel)
    with pytest.raises(SubscriptionUnavailable):
        await subscriptions.read(100)


@pytest.mark.parametrize("paid", [False, True])
async def test_replacement_cannot_close_history_or_trigger_group_inheritance(issuance, paid):
    grant = await issuance.service.issue(100)
    db, panel = issuance.database, issuance.panel
    configure(panel)
    async with db.transaction() as conn:
        await conn.execute("UPDATE catalog_native_group_bindings SET group_name='Destination'")
    panel.cards[0]["createdAt"] += 1
    if paid:
        await CatalogMarkers(db).add("sample", "example")
        panel.cards[0]["desc"] = "TGID=100 PLAN=sample"
    await Maintenance(db, panel, "primary").scan()
    assert await phases(db) == []
    await TrialHistory(db, panel, "primary").observe(now=NOW + timedelta(days=12))
    async with db.connect() as conn:
        assert await ending(conn, grant.id) is None
    assert len(panel.writes) == 1


@pytest.mark.parametrize("missing", [False, True])
async def test_creation_requires_stable_positive_timestamp_on_both_reads(issuance, missing):
    panel = issuance.panel
    before = panel.client

    async def unstable(identifier):
        card = await before(identifier)
        return card.model_copy(update={"created_at": card.created_at + 1})

    async def after_write():
        if missing:
            panel.cards[0]["createdAt"] = 0
        else:
            panel.client = unstable

    panel.after_write = after_write
    assert (await issuance.service.issue(100)).phase == Phase.RECOVERY
    assert (await issuance.service.issue(100)).phase == Phase.RECOVERY
    assert len(panel.writes) == 1


async def test_recreated_card_after_paid_confirmation_is_never_converted(checkout):
    panel, application, trials = runtime(checkout)
    panel.convert_trial = AsyncMock()
    await trials.issue(100)
    reviewed = await proposal(checkout)
    assert reviewed.trial
    order = await checkout.service.confirm(checkout.origin, reviewed)
    await fund(checkout, order)
    panel.cards[0]["createdAt"] += 1
    with pytest.raises(ApplicationUnavailable):
        await application.run(order.id, order.customer_ref)
    panel.convert_trial.assert_not_awaited()
    assert len(panel.writes) == 1


async def test_trial_source_assignment_ignores_replacement(issuance):
    await issuance.service.issue(100)
    db, panel = issuance.database, issuance.panel
    sources = SourceCatalog(db)
    key = await sources.add(input_value(), revision=1, now=NOW)
    await sources.edit(key, assigned([VLESS], trial=True, offer_keys=()), revision=2, now=NOW)
    panel.cards[0]["createdAt"] += 1
    panel.client_for_save = AsyncMock(side_effect=AssertionError("Unverified assignment"))
    panel.save_current = AsyncMock()
    await ApplySources(db, panel, sources, clock=lambda: NOW).scan()
    panel.client_for_save.assert_not_awaited()
    panel.save_current.assert_not_awaited()
