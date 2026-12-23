"""Exercise a retained trial through verified payment and repeat delivery offline."""

from datetime import timedelta

import pytest

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.subscriptions import SubscriptionURLs
from sui_bot.orders.application.service import PaidPurchase
from sui_bot.orders.application.worker import PaidPurchaseWorker
from sui_bot.payments.reconciliation.models import Code
from sui_bot.storage.database import Database
from sui_bot.trials.reading import TrialReads
from tests.test_catalog_publication import catalog as catalog
from tests.test_commercial_runtime import enable_conversion, runtime
from tests.test_profile_labels import put
from tests.test_purchase_checkout import checkout as checkout
from tests.test_purchase_checkout import proposal
from tests.test_review_boundaries import issue
from tests.test_settlement import reconcile


async def links(panel, card):
    context = await panel.subscription_context()
    return SubscriptionURLs.from_native(context.base, card.name, context.formats)


async def trial_invoice(checkout):
    panel, service, trials = runtime(checkout)
    grant = await trials.issue(100)
    enable_conversion(panel, grant)
    before = await panel.client(grant.client_id)
    original = await links(panel, before)
    assert "TEST" in before.desc.split()
    assert original.happ != original.clash
    assert (await trials.issue(100)).client_id == before.id

    review = await proposal(checkout)
    assert review.trial.client_id == before.id
    order = await checkout.service.confirm(checkout.origin, review)
    invoice = await issue(checkout, order)
    return panel, service, before, original, order, invoice


async def test_unexplained_excess_never_converts_the_trial(checkout):
    panel, service, before, _, order, invoice = await trial_invoice(checkout)
    total = order.snapshot.charge.amount_minor / 100 + 3
    result = await reconcile(
        checkout,
        invoice,
        paymentDetails={"currency": "RUB", "amount": total},
        paidAmount=total,
        pendingAmount=0,
        refundedAmount=0,
        comission=2,
        comissionType=0,
    )
    assert result.attempt.code == Code.AMOUNT
    assert result.receipt is None
    await PaidPurchaseWorker(service).apply_pending()
    assert await panel.client(before.id) == before
    panel.convert_trial.assert_not_awaited()


@pytest.mark.parametrize("fee", [0, 4.25])
async def test_trial_payment_preserves_identity_and_both_links_after_restart(checkout, fee):
    if fee:
        await ContentRepository(checkout.database).seed({"remark.trial": RichText(text="Preview")})
        await put(checkout.database, "trial", "Try {tariff}")
        await put(checkout.database, "plan:example", "Paid")
    panel, service, before, original, order, invoice = await trial_invoice(checkout)
    if fee:
        assert before.remark == "Try Preview"
    await reconcile(checkout, invoice, "PENDING")
    assert await panel.client(before.id) == before
    panel.convert_trial.assert_not_awaited()

    checkout.clock.now += timedelta(minutes=5)
    amount = order.snapshot.charge.amount_minor
    total = amount / 100 + fee
    result = await reconcile(
        checkout,
        invoice,
        paymentDetails={"currency": "RUB", "amount": total},
        paidAmount=total,
        pendingAmount=0,
        refundedAmount=0,
        comission=fee,
        comissionType=0,
    )
    assert result.receipt.evidence.order_amount_minor == amount
    assert result.receipt.evidence.customer_fee_minor == int(fee * 100)
    applied = await service.run(order.id, order.customer_ref)
    assert applied.phase == "applied"
    assert applied.client_id == before.id
    after = await panel.client(before.id)
    if fee:
        assert after.remark == "Paid"
    assert after.enable
    assert after.group == "Exact group"
    assert after.expiry > before.expiry
    assert "TGID=100" in after.desc.split()
    assert "PLAN=example" in after.desc.split()
    assert "TEST" not in after.desc.split()
    assert await links(panel, after) == original

    reopened = Database(checkout.database.path)
    restarted = PaidPurchase(reopened, panel, "panel-one", clock=lambda: checkout.clock.now)
    replay = await restarted.run(order.id, order.customer_ref)
    assert replay.client_id == before.id
    assert await panel.client(before.id) == after
    assert len(panel.cards) == 1
    panel.convert_trial.assert_awaited_once()
    assert not await TrialReads(reopened, panel, "panel-one").list(100)
