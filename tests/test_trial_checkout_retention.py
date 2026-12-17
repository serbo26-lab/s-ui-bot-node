"""Trial retention gates new purchases without changing an existing invoice."""

import pytest

from sui_bot.orders.checkout.models import PurchaseUnavailable
from tests.test_catalog_publication import catalog as catalog
from tests.test_commercial_runtime import runtime
from tests.test_native_paid_application import fund
from tests.test_purchase_checkout import checkout as checkout
from tests.test_purchase_checkout import proposal


async def set_retention(db, days):
    async with db.transaction() as conn:
        await conn.execute(
            "UPDATE trial_settings SET retention_days=?,revision=revision+1", (days,)
        )


@pytest.mark.parametrize("days,offset", [(0, 0), (0, 1), (3, 0), (3, 1)])
async def test_expired_trial_is_retained_and_paid_card_is_separate(checkout, days, offset):
    panel, app, trials = runtime(checkout)
    await trials.issue(100)
    await set_retention(checkout.database, days)
    panel.cards[0]["expiry"] = int(checkout.clock.now.timestamp()) - days * 86400 - offset
    original = panel.cards[0].copy()
    reviewed = await proposal(checkout)
    assert reviewed.trial is None
    order = await checkout.service.confirm(checkout.origin, reviewed)
    await set_retention(checkout.database, days + 10)
    await fund(checkout, order)
    applied = await app.run(order.id, order.customer_ref)
    assert applied.client_id != original["id"]
    assert panel.cards[0] == original
    assert len(panel.cards) == 2
    assert await app.run(order.id, order.customer_ref) == applied


async def test_review_rejects_retention_policy_change(checkout):
    panel, _, trials = runtime(checkout)
    await trials.issue(100)
    panel.convert_trial = panel.create_client
    panel.cards[0]["expiry"] = int(checkout.clock.now.timestamp()) - 1
    reviewed = await proposal(checkout)
    assert reviewed.trial
    await set_retention(checkout.database, 0)
    with pytest.raises(PurchaseUnavailable):
        await checkout.service.confirm(checkout.origin, reviewed)
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_window_closing_during_reservation_requires_new_review(checkout):
    from datetime import timedelta

    panel, _, trials = runtime(checkout)
    await trials.issue(100)
    panel.convert_trial = panel.create_client
    await set_retention(checkout.database, 0)
    panel.cards[0]["expiry"] = int(checkout.clock.now.timestamp()) + 1
    reviewed = await proposal(checkout)
    fence = checkout.service.fence

    async def cross_boundary(conn, actor, proposal):
        await fence(conn, actor, proposal)
        checkout.clock.now += timedelta(seconds=1)

    checkout.service.fence = cross_boundary
    with pytest.raises(PurchaseUnavailable):
        await checkout.service.confirm(checkout.origin, reviewed)
    assert await checkout.ledger.active(checkout.customer.reference) is None


@pytest.mark.parametrize("change", ["expiry", "desc", "removed"])
async def test_separate_purchase_checks_old_card_again_before_send(checkout, change):
    from sui_bot.orders.application.models import ApplicationUnavailable

    panel, application, trials = runtime(checkout)
    await trials.issue(100)
    await set_retention(checkout.database, 0)
    panel.cards[0]["expiry"] = int(checkout.clock.now.timestamp())
    reviewed = await proposal(checkout)
    order = await checkout.service.confirm(checkout.origin, reviewed)
    await fund(checkout, order)
    if change == "removed":
        panel.cards.clear()
        await application.run(order.id, order.customer_ref)
        assert len(panel.writes) == 2
        return
    if change == "expiry":
        panel.cards[0]["expiry"] += 1800
    else:
        panel.cards[0]["desc"] = "TGID=101 TEST"
    with pytest.raises(ApplicationUnavailable):
        await application.run(order.id, order.customer_ref)
    assert len(panel.writes) == 1
