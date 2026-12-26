"""Funded native purchase preserves payment evidence through claim, failure and retry."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import aiosqlite
import pytest

from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.integrations.panel.errors import PanelCommandOutcomeUnknown, PanelError
from sui_bot.integrations.panel.native.trial_conversion import trial_fingerprint
from sui_bot.orders.application.edits import Outcome
from sui_bot.orders.application.models import ApplicationPhase, ApplicationUnavailable
from sui_bot.orders.application.service import PaidPurchase
from sui_bot.orders.application.worker import PaidPurchaseWorker
from sui_bot.orders.checkout.models import RetainedTrial
from sui_bot.orders.models import ActiveOrderConflict, OrderUnavailable
from sui_bot.orders.targets import TrialWindow
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from sui_bot.trials.issuance import TrialIssuance
from tests.native_panel_fixtures import detail
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_catalog_drafts import NOW
from tests.test_catalog_publication import catalog as catalog
from tests.test_invoice_expiry_upgrade import versions
from tests.test_orders import order_setup, reserve
from tests.test_payment_evidence import MERCHANT, TRANSACTION, Reader, observation
from tests.test_purchase_checkout import checkout as checkout
from tests.test_purchase_checkout import proposal, trial
from tests.trial_fixtures import Panel


async def order_for(checkout):
    reviewed = await proposal(checkout)
    return await checkout.service.confirm(checkout.origin, reviewed)


async def fund(checkout, order):
    stamp = checkout.clock.now
    evidence = PaymentEvidenceLedger(checkout.database)
    reference = await evidence.register(
        order.id, order.customer_ref, TRANSACTION, MERCHANT, now=stamp
    )
    return await evidence.verify(
        order.id,
        order.customer_ref,
        Reader(observation(SimpleNamespace(reference=reference))),
        now=stamp,
    )


def service_for(checkout):
    panel = Panel()
    panel.group = panel.group.model_copy(update={"name": "Exact group"})
    application = PaidPurchase(
        checkout.database, panel, "panel-one", clock=lambda: checkout.clock.now
    )
    return panel, application


async def test_exact_paid_terms_current_group_and_one_hold_release(checkout):
    async with checkout.database.transaction() as connection:
        await connection.execute(
            "UPDATE catalog_periods SET quota_bytes=5234, auto_reset=1, reset_days=5"
        )
    order = await order_for(checkout)
    receipt = await fund(checkout, order)
    panel, application = service_for(checkout)
    flags = FeatureRepository(checkout.database)
    initial = await flags.get()
    await flags.configure(Feature.CATALOG, False, expected_revision=initial.revision)
    async with checkout.database.transaction() as connection:
        await connection.execute(
            "UPDATE catalog_periods SET price_minor=200000, days=120, "
            "quota_bytes=99999, reset_days=7"
        )
        await connection.execute(
            "UPDATE catalog_native_group_bindings SET group_name='Changed group' WHERE offer_key=?",
            (order.snapshot.offer_key,),
        )
    panel.group = panel.group.model_copy(update={"name": "Changed group"})
    checkout.clock.now += timedelta(minutes=7)
    applied = await application.run(order.id, order.customer_ref)
    assert applied.phase == ApplicationPhase.APPLIED
    assert applied.client_id == 20
    assert panel.writes == [applied.target]
    assert applied.target.group == "Changed group"
    assert applied.target.desc == "TGID=100 PLAN=example PERIOD=month PERIOD_DAYS=30"
    assert applied.target.volume == order.snapshot.terms.quota_bytes
    assert applied.target.auto_reset
    assert applied.target.reset_days == 5
    assert applied.target.next_reset == int((checkout.clock.now + timedelta(days=5)).timestamp())
    assert applied.target.expiry == int((checkout.clock.now + timedelta(days=30)).timestamp())
    assert await checkout.ledger.active(order.customer_ref) is None
    actual = await FinancialOrders(checkout.database).get(order.id, order.customer_ref)
    assert actual.order == order
    assert actual.receipt == receipt
    assert actual.application == applied
    assert not actual.held

    latest = await flags.get()
    await flags.configure(Feature.CATALOG, True, expected_revision=latest.revision)
    replacement = await checkout.ledger.reserve(
        order.customer_ref, "c" * 32, order.snapshot, now=checkout.clock.now
    )
    assert await application.run(order.id, order.customer_ref) == applied
    assert await checkout.ledger.active(order.customer_ref) == replacement
    assert panel.writes == [applied.target]


async def test_money_and_scope_are_required_before_any_native_write(checkout):
    order = await order_for(checkout)
    panel, application = service_for(checkout)
    with pytest.raises(ApplicationUnavailable):
        await application.run(order.id, order.customer_ref)
    with pytest.raises(OrderUnavailable):
        await application.run(order.id, "another-customer")
    assert panel.writes == []
    assert await checkout.ledger.active(order.customer_ref) == order


async def test_existing_trial_target_stays_funded_without_an_unrequested_new_card(checkout):
    checkout.admission.trial = trial(checkout)
    order = await order_for(checkout)
    receipt = await fund(checkout, order)
    panel, application = service_for(checkout)
    with pytest.raises(ApplicationUnavailable):
        await application.run(order.id, order.customer_ref)
    saved = await FinancialOrders(checkout.database).get(order.id, order.customer_ref)
    assert saved.receipt == receipt
    assert saved.held
    assert saved.application is None
    assert panel.writes == []


@pytest.mark.parametrize("outcome", ["lost_reply", "delayed", "rejected"])
async def test_retained_trial_conversion_distinguishes_conflict_from_lost_reply(checkout, outcome):
    rejected = outcome == "rejected"
    panel, application = service_for(checkout)
    issuance = TrialIssuance(
        checkout.database,
        panel,
        "panel-one",
        lambda actor: actor == 100,
        clock=lambda: checkout.clock.now,
    )
    issued = await issuance.issue(100)
    before = panel.cards[0]
    before.update(up=9, down=31, totalUp=101, totalDown=401)
    card = await panel.client(issued.client_id)
    checkout.admission.trial = RetainedTrial(
        customer_ref=checkout.customer.reference,
        panel_key="panel-one",
        client_id=card.id,
        client_name=card.name,
        window=TrialWindow(
            client_fingerprint=trial_fingerprint(card), expiry=card.expiry, retention_days=10
        ),
    )
    order = await order_for(checkout)
    await fund(checkout, order)
    converted = []

    async def convert(expected, target):
        converted.append(target)
        assert expected.is_source(await panel.client(card.id), target.name)
        panel.cards[0] = (
            before
            | target.model_dump(by_alias=True)
            | {"enable": True, "up": 0, "down": 0, "totalUp": 115, "totalDown": 440}
        )
        if outcome == "delayed":
            panel.failure = PanelError("transport_error")
        if rejected:
            raise PanelError("client_identity_conflict", status=412)
        raise PanelCommandOutcomeUnknown()

    panel.convert_trial = convert
    checkout.clock.now += timedelta(hours=4)
    applied = await application.run(order.id, order.customer_ref)
    if outcome == "delayed":
        assert applied.phase == ApplicationPhase.NEEDS_REVIEW
        panel.failure = None
        restarted = PaidPurchase(Database(checkout.database.path), panel, "panel-one")
        await PaidPurchaseWorker(restarted).apply_pending()
        applied = (
            await FinancialOrders(checkout.database).get(order.id, order.customer_ref)
        ).application
    if rejected:
        assert applied.phase == ApplicationPhase.NEEDS_REVIEW
        assert applied.edit_outcome == "rejected"
        restored_db = Database(checkout.database.path)
        restarted = PaidPurchase(restored_db, panel, "panel-one")
        assert await restarted.run(order.id, order.customer_ref) == applied
        assert (await FinancialOrders(restored_db).get(order.id, order.customer_ref)).held
        assert len(converted) == 1
        return
    assert applied.phase == ApplicationPhase.APPLIED
    assert applied.edit_outcome == "unknown"
    assert applied.client_id == card.id == 20
    assert applied.target.name == card.name
    assert applied.target.expiry == int((checkout.clock.now + timedelta(days=30)).timestamp())
    assert "TEST" not in applied.target.desc.split()
    assert len(panel.writes) == 1
    assert len(converted) == 1
    restored = await panel.client(card.id)
    assert restored.up == restored.down == 0
    assert restored.total_up >= card.total_up + card.up
    assert restored.total_down >= card.total_down + card.down
    assert panel.cards[0]["config"] == before["config"]
    assert await application.run(order.id, order.customer_ref) == applied
    assert len(converted) == 1


async def test_concurrent_application_and_lost_response_still_create_one_card(checkout):
    order = await order_for(checkout)
    await fund(checkout, order)
    panel, application = service_for(checkout)
    committed = asyncio.Event()
    release = asyncio.Event()

    async def lost_reply():
        committed.set()
        await release.wait()
        raise PanelCommandOutcomeUnknown()

    panel.after_write = lost_reply
    first = asyncio.create_task(application.run(order.id, order.customer_ref))
    try:
        await asyncio.wait_for(committed.wait(), 10)
        second = await application.run(order.id, order.customer_ref)
        assert second.phase == ApplicationPhase.APPLIED
    finally:
        release.set()
        original = await first
    assert second.edit_outcome is None
    assert original == replace(second, edit_outcome=Outcome.UNKNOWN)
    assert len(panel.writes) == 1


async def test_crash_after_claim_never_repeats_native_create_and_can_recover_exact_card(checkout):
    from sui_bot.referrals.service import Referrals, summary
    from tests.test_commercial_runtime import register

    await register(checkout, 200)
    assert await Referrals(checkout.database).accept(100, "ref_200", checkout.clock.now)
    order = await order_for(checkout)
    await fund(checkout, order)
    panel, application = service_for(checkout)

    async def before_write(_target):
        raise asyncio.CancelledError()

    panel.create_client = before_write
    with pytest.raises(asyncio.CancelledError):
        await application.run(order.id, order.customer_ref)
    restarted_panel = Panel()
    restarted = PaidPurchase(
        Database(checkout.database.path),
        restarted_panel,
        "panel-one",
        clock=lambda: checkout.clock.now,
    )
    needs_review = await restarted.run(order.id, order.customer_ref)
    assert needs_review.phase == ApplicationPhase.NEEDS_REVIEW
    assert restarted_panel.writes == []
    with pytest.raises(ActiveOrderConflict):
        await checkout.ledger.reserve(
            order.customer_ref, "c" * 32, order.snapshot, now=checkout.clock.now
        )
    restarted_panel.cards = [detail(id=20, **(needs_review.target.wire() | {"volume": 1}))]
    assert (
        await restarted.run(order.id, order.customer_ref)
    ).phase == ApplicationPhase.NEEDS_REVIEW
    async with checkout.database.connect() as conn:
        assert (await summary(conn, 200)).qualified == 0
    restarted_panel.cards = [detail(id=20, **needs_review.target.wire())]
    await PaidPurchaseWorker(restarted).apply_pending()
    recovered = await FinancialOrders(checkout.database).get(order.id, order.customer_ref)
    assert recovered.application.phase == ApplicationPhase.APPLIED
    async with checkout.database.connect() as conn:
        assert (await summary(conn, 200)).qualified == 1
    assert restarted_panel.writes == []


async def test_applied_evidence_cannot_be_reset_to_a_new_send_claim(checkout):
    order = await order_for(checkout)
    await fund(checkout, order)
    _, application = service_for(checkout)
    result = await application.run(order.id, order.customer_ref)
    async with checkout.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError, match="immutable"):
            await connection.execute(
                "UPDATE commercial_access_applications "
                "SET phase='claimed',native_client_id=NULL,observed_at=NULL WHERE order_id=?",
                (order.id,),
            )
    assert await application.run(order.id, order.customer_ref) == result


async def test_worker_applies_a_durable_receipt_after_restart_once(checkout):
    order = await order_for(checkout)
    panel, _ = service_for(checkout)
    restarted = PaidPurchaseWorker(
        PaidPurchase(
            Database(checkout.database.path), panel, "panel-one", clock=lambda: checkout.clock.now
        )
    )
    await restarted.apply_pending()
    assert panel.writes == []
    await fund(checkout, order)

    await restarted.apply_pending()
    await restarted.apply_pending()
    assert len(panel.writes) == 1
    stored = await FinancialOrders(checkout.database).get(order.id, order.customer_ref)
    assert stored.application.phase == ApplicationPhase.APPLIED
    assert not stored.held


async def test_upgrade_48_preserves_paid_order_and_does_not_infer_fulfilment(tmp_path, monkeypatch):
    with monkeypatch.context() as previous:
        previous.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:48])
        legacy = await order_setup(tmp_path / "schema48.sqlite")
    order = await reserve(legacy)
    fixture = SimpleNamespace(database=legacy.database, clock=SimpleNamespace(now=NOW))
    receipt = await fund(fixture, order)
    before = await versions(legacy.database)

    with monkeypatch.context() as upgrade:
        upgrade.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:49])
        await migrations.migrate(legacy.database)
    after = await versions(legacy.database)
    assert after[:48] == before
    assert after[-1][0] == 49
    await migrations.migrate(legacy.database)
    assert (await versions(legacy.database))[:49] == after
    saved = await FinancialOrders(legacy.database).get(order.id, order.customer_ref)
    assert saved.order == order
    assert saved.receipt == receipt
    assert saved.obligation is not None
    assert saved.application is None
    with pytest.raises(ActiveOrderConflict):
        await reserve(legacy, request="c" * 32)
