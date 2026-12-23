"""Real SQL grants, checkout, referral qualification and replay with invented identities."""

import asyncio
from datetime import timedelta

import pytest

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.orders.checkout.models import PurchaseUnavailable
from sui_bot.orders.checkout.native import NativeAdmission
from sui_bot.orders.checkout.service import PurchaseCheckout
from sui_bot.referrals.service import Mode, Policy, Referrals, Summary, summary
from sui_bot.trials.issuance import TrialIssuance
from sui_bot.trials.models import TrialUnavailable
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.test_catalog_publication import catalog as catalog
from tests.test_native_paid_application import fund, order_for, service_for
from tests.test_purchase_checkout import checkout as checkout
from tests.test_purchase_checkout import proposal


def test_cap_rounding_floor_and_pauses():
    for mode in Mode:
        policy = Policy(1, mode, 500, 250, 5000)
        assert not policy.effective(0)
        assert policy.effective(19) == policy.effective(30) == (0 if mode == Mode.PAUSED else 5000)
        current = Summary(policy, 9, 2)
        assert current.charge(10100).amount_minor == (10100 if mode == Mode.PAUSED else 9300)
        assert current.charge(100).amount_minor == 100
        with pytest.raises(PurchaseUnavailable):
            current.charge(99)


async def register(checkout, actor):
    return await CustomerRepository(checkout.database).observe(
        TelegramIdentity(telegram_id=actor, username=None, first_name="Example"), checkout.clock.now
    )


async def test_only_first_real_execution_qualifies_and_switch_is_versioned(checkout):
    database, now = checkout.database, checkout.clock.now
    refs = Referrals(database)
    inviter = await register(checkout, 200)
    for invalid in ("ref_100", "ref_300", "ref_0", "ref_9223372036854775808", "ref_200 "):
        assert not await refs.accept(100, invalid, now)
    assert sorted(await asyncio.gather(*[refs.accept(100, "ref_200", now) for _ in range(2)])) == [
        False,
        True,
    ]
    panel, application = service_for(checkout)
    order = await order_for(checkout)
    await fund(checkout, order)
    assert (await refs.charge(inviter.reference, 10000)).discount_minor == 0
    await application.run(order.id, order.customer_ref)
    await application.run(order.id, order.customer_ref)
    assert len(panel.writes) == 1
    async with database.connect() as conn:
        result = await summary(conn, 200)
        assert (result.invited, result.qualified, result.discount) == (1, 1, 500)
    await register(checkout, 300)
    await refs.switch(200, 1, Mode.PAUSED, now)
    with pytest.raises(PurchaseUnavailable):
        await refs.switch(200, 1, Mode.ENABLED, now)
    assert not await refs.accept(300, "ref_200", now)
    assert not (await refs.charge(inviter.reference, 10000)).discount_minor
    await refs.switch(200, 2, Mode.EARNED, now)
    assert not await refs.accept(300, "ref_200", now)
    assert (await refs.charge(inviter.reference, 10000)).discount_minor == 500
    await refs.switch(200, 3, Mode.ENABLED, now)
    assert not await refs.accept(100, "ref_300", now)
    assert await refs.accept(300, "ref_200", now)


def runtime(checkout):
    panel, application = service_for(checkout)
    panel.convert_trial = None
    db = checkout.database
    admission = NativeAdmission(db, panel, "panel-one")
    checkout.service = PurchaseCheckout(
        db,
        panel,
        "panel-one",
        Referrals(db),
        lambda _: True,
        admission=admission,
        fence=admission.fence,
        clock=lambda: checkout.clock.now,
    )
    trials = TrialIssuance(db, panel, "panel-one", lambda _: True, clock=lambda: checkout.clock.now)
    return panel, application, trials


async def test_separate_paid_purchase_leaves_disabled_sibling_untouched(checkout):
    from tests.native_panel_fixtures import detail

    panel, application, _ = runtime(checkout)
    disabled = detail(enable=False, desc="TGID=100 PLAN=example", group="Exact group")
    panel.cards = [disabled.copy()]
    order = await order_for(checkout)
    await fund(checkout, order)
    for _ in range(2):
        await application.run(order.id, order.customer_ref)
    assert panel.cards[0] == disabled
    assert len(panel.cards) == 2
    assert panel.cards[1]["enable"]
    assert panel.cards[1]["id"] != disabled["id"]


async def test_real_admission_observes_absence_and_single_creation(checkout):
    panel, application, trials = runtime(checkout)
    good = panel.group
    panel.group = good.model_copy(update={"node_ids": ()})
    with pytest.raises(PurchaseUnavailable):
        await proposal(checkout)
    panel.group = good
    panel.failure = PanelError("protocol_error")
    with pytest.raises(PanelError):
        await proposal(checkout)
    panel.failure = None
    reviewed = await proposal(checkout)
    assert not reviewed.trial
    assert not reviewed.charge.discount_minor
    first, second = await asyncio.gather(
        *[checkout.service.confirm(checkout.origin, reviewed) for _ in range(2)]
    )
    assert first == second
    with pytest.raises(TrialUnavailable):
        await trials.issue(100)
    await fund(checkout, first)
    await application.run(first.id, first.customer_ref)
    assert len(panel.writes) == 1


def enable_conversion(panel, grant):
    from unittest.mock import AsyncMock

    async def convert(expected, target):
        source = panel.cards[0]
        assert expected.is_source(await panel.client(grant.client_id), target.name)
        panel.cards[0] = (
            source
            | target.model_dump(by_alias=True)
            | {
                "enable": True,
                "up": 0,
                "down": 0,
                "totalUp": source["totalUp"] + source["up"],
                "totalDown": source["totalDown"] + source["down"],
            }
        )

    panel.convert_trial = AsyncMock(side_effect=convert)


@pytest.mark.parametrize("late_payment", [False, True])
async def test_retained_card_conversion_and_changed_owner(checkout, late_payment):
    from tests.test_customer_checkout import Creator
    from tests.test_review_boundaries import issue

    panel, application, trials = runtime(checkout)
    before = await proposal(checkout)
    grant = await trials.issue(100)

    enable_conversion(panel, grant)
    if late_payment:
        panel.cards[0]["expiry"] = int(checkout.clock.now.timestamp()) - 10 * 86400 + 1
    with pytest.raises(PurchaseUnavailable):
        await checkout.service.confirm(checkout.origin, before)
    reviewed = await proposal(checkout)
    assert reviewed.trial.client_id == grant.client_id
    source = panel.cards[0]
    panel.cards[0] = source | {"desc": "TGID=101 TEST"}
    with pytest.raises(PurchaseUnavailable):
        await checkout.service.confirm(checkout.origin, reviewed)
    panel.cards[0] = source
    order = await checkout.service.confirm(checkout.origin, reviewed)
    assert "expired_trial" not in order.snapshot.target.model_dump()
    if late_payment:
        await issue(checkout, order, Creator())
        checkout.clock.now += timedelta(seconds=2)
        assert await checkout.service.confirm(checkout.origin, reviewed) == order
    await fund(checkout, order)
    checkout.clock.now += timedelta(hours=1)
    applied = await application.run(order.id, order.customer_ref)
    assert applied.client_id == grant.client_id
    assert "TEST" not in panel.cards[0]["desc"]
    assert len(panel.writes) == 1


@pytest.mark.parametrize("closed", [True, False])
async def test_manual_requires_role_and_later_verified_money_does_not_repeat(
    checkout, closed, tmp_path
):
    from sui_bot.content.models import RichText
    from sui_bot.content.repository import ContentRepository
    from sui_bot.orders.application.manual import ManualFulfillment
    from sui_bot.orders.application.models import ApplicationUnavailable
    from sui_bot.orders.application.worker import PaidPurchaseWorker
    from sui_bot.orders.closure.service import LocalOrderClosure
    from sui_bot.payments.reading.repository import FinancialOrders
    from sui_bot.telegram.access_notices import AccessNotices
    from sui_bot.telegram.copy import SqlCopy
    from tests.support.telegram_app import create_harness

    db = checkout.database
    now = checkout.clock.now
    await register(checkout, 200)
    assert await Referrals(db).accept(100, "ref_200", now)
    panel, application = service_for(checkout)
    order = await order_for(checkout)
    if closed:
        await LocalOrderClosure(db).abandon(100, order.id, now=now)
    else:
        from tests.support.payment_ledger import PaymentEvidenceLedger
        from tests.test_payment_evidence import MERCHANT, TRANSACTION

        await PaymentEvidenceLedger(db).register(
            order.id, order.customer_ref, TRANSACTION, MERCHANT, now=now
        )
    service = ManualFulfillment(db, lambda actor: actor == 200, "panel-one")
    with pytest.raises(ApplicationUnavailable):
        await service.authorize(100, order, now=now)
    await asyncio.gather(*(service.authorize(200, order, now=now) for _ in range(2)))
    await PaidPurchaseWorker(application).apply_pending()
    saved = await FinancialOrders(db).get(order.id, order.customer_ref)
    assert saved.application.client_id
    assert saved.manual_actor == 200
    assert saved.receipt is None
    assert saved.obligation is None
    async with db.connect() as conn:
        assert (await summary(conn, 200)).qualified == 0
    if not closed:
        await fund(checkout, order)
        await PaidPurchaseWorker(application).apply_pending()
        assert (await FinancialOrders(db).get(order.id, order.customer_ref)).receipt
        await fund(checkout, order)
        async with db.connect() as conn:
            assert (await summary(conn, 200)).qualified == 1
            async with conn.execute("SELECT COUNT(*) FROM referral_contributions") as rows:
                assert (await rows.fetchone())[0] == 1
    assert len(panel.writes) == 1
    app = await create_harness(tmp_path)
    content = ContentRepository(db)
    await content.seed(
        {"menu.subscriptions": RichText("Cards"), "checkout.status.applied": RichText("Done")}
    )
    try:
        for _ in range(2):
            await AccessNotices(app.bot, db, SqlCopy(content), lambda actor: actor == 100).deliver()
        assert len([c for c in app.session.calls if c.__api_method__ == "sendMessage"]) == 1
        async with (
            db.connect() as conn,
            conn.execute("SELECT state FROM delivery_notices") as cursor,
        ):
            assert (await cursor.fetchone())[0] == "sent"
    finally:
        await app.bot.session.close()
