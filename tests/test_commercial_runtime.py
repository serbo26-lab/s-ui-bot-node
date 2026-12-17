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
    assert not reviewed.trial and not reviewed.charge.discount_minor
    first, second = await asyncio.gather(
        *[checkout.service.confirm(checkout.origin, reviewed) for _ in range(2)]
    )
    assert first == second
    with pytest.raises(TrialUnavailable):
        await trials.issue(100)
    await fund(checkout, first)
    await application.run(first.id, first.customer_ref)
    assert len(panel.writes) == 1


async def test_retained_card_conversion_and_changed_owner(checkout):
    panel, application, trials = runtime(checkout)
    before = await proposal(checkout)
    grant = await trials.issue(100)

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

    panel.convert_trial = convert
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
    await fund(checkout, order)
    checkout.clock.now += timedelta(hours=1)
    applied = await application.run(order.id, order.customer_ref)
    assert applied.client_id == grant.client_id
    assert "TEST" not in panel.cards[0]["desc"]
    assert len(panel.writes) == 1
