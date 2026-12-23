"""Actual signed-off orders and independent fake provider reads exercise correction."""

from datetime import timedelta
from types import SimpleNamespace

import pytest

from sui_bot.integrations.panel.native.trial_conversion import EditableTrial
from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.access.reversal import Corrections
from tests.reconciliation_fixtures import system
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_access_lifecycle import selection
from tests.test_catalog_publication import catalog as catalog
from tests.test_native_paid_application import fund, order_for, service_for
from tests.test_payment_evidence import Reader, observation
from tests.test_purchase_checkout import checkout as checkout
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


async def refund(db, order, now):
    ref = await PaymentEvidenceLedger(db).reference(order.id, order.customer_ref)
    journal = SimpleNamespace(reference=ref)
    amount = observation(journal).amount
    value = observation(journal, status="CHARGEBACKED", refunded_amount=amount)
    context = system(SimpleNamespace(orders=SimpleNamespace(database=db)), reader=Reader(value))
    context.times[0] = now + timedelta(days=1)
    result = await context.service.run(ref.expected.transaction_id)
    assert result.receipt
    async with (
        db.connect() as conn,
        conn.execute("SELECT state FROM payment_adjustments WHERE order_id=?", (order.id,)) as cur,
    ):
        assert (await cur.fetchone())[0] == "full"


async def state(db, order):
    async with (
        db.connect() as conn,
        conn.execute("SELECT phase FROM service_corrections WHERE order_id=?", (order.id,)) as cur,
    ):
        return (await cur.fetchone())[0]


@pytest.mark.parametrize("kind", ["renew", "change"])
@pytest.mark.parametrize("changed", ["none", "owner", "traffic", "expiry", "zero", "unbound"])
async def test_last_contribution_recovery_keeps_live_usage(issuance, kind, changed):
    db, panel = issuance.database, issuance.panel
    service, view, key, _ = await selection(
        issuance,
        kind,
        price=13000,
        acknowledged=True,
        group="Manual" if changed == "unbound" else "Synthetic group",
    )
    before = panel.cards[0].copy()
    order = await service.confirm(view, key, NOW)
    await fund(issuance, order)
    await AccessWorker(db, panel, "primary", lambda: NOW).scan()
    assert len(panel.writes) == 1
    await refund(db, order, NOW)
    card = panel.cards[0]
    card["up"] += 123
    if changed == "owner":
        card["desc"] = card["desc"].replace("TGID=100", "TGID=101")
    if changed == "traffic":
        card["totalUp"] += 10
    if changed == "expiry":
        card["expiry"] += 10
    if changed == "zero":
        card.update(up=0, down=0)
    for _ in range(2):
        await Corrections(db, panel, "primary").scan()
    if changed != "none":
        assert await state(db, order) == "review"
        assert len(panel.writes) == 1
        return
    assert await state(db, order) == "corrected"
    assert len(panel.writes) == 2
    for name in ("name", "desc", "enable", "volume", "expiry", "group", "autoReset", "nextReset"):
        assert panel.cards[0][name] == before[name]
    assert panel.cards[0]["up"] == before["up"] + 123


async def test_only_acquisition_disables_and_keeps_native_identity(checkout):
    order = await order_for(checkout)
    await fund(checkout, order)
    panel, application = service_for(checkout)
    await application.run(order.id, order.customer_ref)
    await refund(checkout.database, order, checkout.clock.now)
    card = panel.cards[0]
    card["remark"] = ""
    card["down"] = 33
    before = card.copy()

    async def write(edit):
        wire = edit.wire(EditableTrial.model_validate(card))
        assert wire.pop("preserveTraffic") is True
        card.update(wire)
        panel.writes.append(edit)

    panel.edit_access = write
    await Corrections(checkout.database, panel, application.panel_key).scan()
    assert await state(checkout.database, order) == "corrected"
    assert card == before | {"enable": False}


async def test_exact_finite_quota_reversal_after_crash_before_readback(issuance, monkeypatch):
    db, panel = issuance.database, issuance.panel
    async with db.transaction() as conn:
        await conn.execute("UPDATE catalog_periods SET reset_days=NULL,auto_reset=0")
    from tests import test_access_lifecycle as scenario

    original = scenario.detail
    monkeypatch.setattr(
        scenario,
        "detail",
        lambda **v: original(**(v | {"nextReset": 0, "resetDays": 0, "autoReset": False})),
    )
    service, view, key, _ = await selection(
        issuance, "renew", group="Synthetic group", acknowledged=True
    )
    order = await service.confirm(view, key, NOW)
    await fund(issuance, order)
    await AccessWorker(db, panel, "primary", lambda: NOW).scan()
    assert panel.cards[0]["volume"] == 2000
    await refund(db, order, NOW)
    handler = Corrections(db, panel, "primary")

    async def crash(*args):
        raise RuntimeError("interrupted")

    monkeypatch.setattr(handler, "readback", crash)
    with pytest.raises(RuntimeError, match="interrupted"):
        await handler.scan()
    assert await state(db, order) == "claimed"
    assert panel.cards[0]["volume"] == 1000
    await Corrections(db, panel, "primary").scan()
    assert len(panel.writes) == 2
    assert await state(db, order) == "corrected"
    async with (
        db.connect() as conn,
        conn.execute(
            "SELECT card FROM service_before UNION ALL SELECT card FROM service_after"
        ) as cur,
    ):
        approved = await cur.fetchall()
    assert len(approved) == 2
    assert all("synthetic-vpn-key" not in row[0] for row in approved)


async def test_refund_suppresses_prepared_access_notice_after_restart(checkout, tmp_path):
    from dataclasses import replace

    from sui_bot.content.models import RichText
    from sui_bot.content.repository import ContentRepository
    from sui_bot.telegram.access_notices import AccessNotices
    from sui_bot.telegram.copy import SqlCopy
    from tests.support.telegram_app import create_harness

    db = checkout.database
    order = await order_for(checkout)
    await fund(checkout, order)
    _, application = service_for(checkout)
    await application.run(order.id, order.customer_ref)
    content = ContentRepository(db)
    await content.seed(
        {"menu.subscriptions": RichText("Cards"), "checkout.status.applied": RichText("Done")}
    )
    app = await create_harness(tmp_path)
    try:
        notices = AccessNotices(app.bot, db, SqlCopy(content), lambda actor: True)
        job_id = await notices.plan(order.id, 100, order.snapshot.kind)
        job = await notices.repository.get(job_id)
        assert await notices.eligible(job)
        assert not await notices.eligible(replace(job, recipient_id=101))
        await refund(db, order, checkout.clock.now)
        assert not await notices.eligible(job)
        await notices.runner.next(job_id)
        await AccessNotices(app.bot, db, SqlCopy(content), lambda actor: True).deliver()
        assert not app.session.calls
    finally:
        await app.bot.session.close()


@pytest.mark.parametrize("kind", ["renew", "change"])
async def test_unknown_edit_recovers_service_without_authorizing_automatic_reversal(issuance, kind):
    db, panel = issuance.database, issuance.panel
    service, view, key, _ = await selection(issuance, kind, price=13000, group="Synthetic group")
    order = await service.confirm(view, key, NOW)
    await fund(issuance, order)
    applied = await AccessWorker(db, panel, "primary", lambda: NOW).apply(order.id)
    assert applied.phase == "applied"
    assert applied.edit_outcome == "unknown"
    current = panel.cards[0].copy()
    await refund(db, order, NOW)
    for _ in range(2):
        await Corrections(db, panel, "primary").scan()
    assert await state(db, order) == "review"
    assert len(panel.writes) == 1
    assert panel.cards[0] == current
