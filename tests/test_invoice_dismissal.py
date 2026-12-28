"""Dismissal is local. Late provider evidence still belongs to the original order."""

import asyncio
from datetime import timedelta

import pytest

from sui_bot.orders.closure.models import OrderClosureUnsafe
from sui_bot.orders.closure.service import LocalOrderClosure
from sui_bot.orders.closure.staff import close
from sui_bot.orders.models import OrderUnavailable
from sui_bot.payments.reading.history import History, Mode
from sui_bot.storage import migrations
from tests.test_access_lifecycle import DAY, selection
from tests.test_late_renewals import apply, invoice
from tests.test_settlement import reconcile, state
from tests.trial_fixtures import issuance as issuance


async def pair(ctx):
    service, _, _, review = await selection(
        ctx, "renew", acknowledged=True, group="Synthetic group"
    )
    first = await invoice(ctx, service, review.choice)
    await reconcile(ctx, first, "PENDING")
    return first, service, review.choice


@pytest.mark.parametrize("old_status", ["CONFIRMED", "CANCELED"])
async def test_reissue_before_terminal_status_preserves_both_references(issuance, old_status):
    ctx = issuance
    first, service, choice = await pair(ctx)
    expiry = ctx.panel.cards[0]["expiry"]
    await LocalOrderClosure(ctx.database).close_invoice(100, first.order.id, now=ctx.clock.now)
    history = History(ctx.database, lambda actor: actor == 200)
    assert (await history.page(200, staff=True, mode=Mode.CLOSED)).count == 1
    assert (await history.page(200, staff=True, mode=Mode.AWAITING)).count == 0
    second = await invoice(ctx, service, choice)
    assert first.reference.expected.transaction_id != second.reference.expected.transaction_id
    ctx.clock.now += timedelta(minutes=5)
    await reconcile(ctx, first, old_status)
    if old_status == "CONFIRMED":
        assert (await apply(ctx, first)).phase == "applied"
        assert (await apply(ctx, first)).phase == "applied"
    else:
        assert (await state(ctx, first)).closure
    assert (await state(ctx, second)).held
    await reconcile(ctx, second)
    assert (await apply(ctx, second)).phase == "applied"
    periods = 2 if old_status == "CONFIRMED" else 1
    assert len(ctx.panel.writes) == periods
    assert ctx.panel.cards[0]["expiry"] == expiry + periods * 30 * DAY


async def test_wrong_owner_and_simultaneous_closures(issuance):
    ctx = issuance
    first, service, choice = await pair(ctx)
    local = LocalOrderClosure(ctx.database)
    key = first.order.id
    with pytest.raises(OrderUnavailable):
        await local.close_invoice(999, key, now=ctx.clock.now)
    with pytest.raises(OrderClosureUnsafe):
        await close(
            ctx.database, lambda _: False, 100, key, first.order.customer_ref, ctx.clock.now
        )
    results = await asyncio.gather(
        local.close_invoice(100, key, now=ctx.clock.now),
        close(ctx.database, lambda _: True, 100, key, first.order.customer_ref, ctx.clock.now),
        return_exceptions=True,
    )
    assert results.count(None) == 1
    assert sum(isinstance(x, OrderClosureUnsafe) for x in results) == 1
    fresh = await invoice(ctx, service, choice)
    with pytest.raises(OrderClosureUnsafe):
        await local.close_invoice(100, key, now=ctx.clock.now)
    assert (await state(ctx, fresh)).held


async def test_receipt_wins_against_stale_confirmation(issuance):
    ctx = issuance
    first, _, _ = await pair(ctx)
    ctx.clock.now += timedelta(minutes=5)
    await reconcile(ctx, first)
    closure = LocalOrderClosure(ctx.database)
    with pytest.raises(OrderClosureUnsafe):
        await closure.close_invoice(100, first.order.id, now=ctx.clock.now)
    saved = await state(ctx, first)
    assert saved.receipt
    assert saved.held
    assert not saved.dismissed


async def test_upgrade_releases_old_unpaid_dismissal(issuance):
    ctx = issuance
    first, service, choice = await pair(ctx)
    async with ctx.database.transaction() as conn:
        for sql in (
            "DROP TRIGGER forget_warp_policy",
            "DROP TABLE warp_receipts",
            "DROP TABLE warp_policies",
            "DROP TRIGGER forget_local_selection",
            "DROP TABLE selected_listeners",
            "DROP TABLE local_selections",
        ):
            await conn.execute(sql)
        await conn.execute("DELETE FROM schema_migrations WHERE version>=71")
        await conn.execute("INSERT INTO invoice_dismissals VALUES(?,1)", (first.order.id,))
    await migrations.migrate(ctx.database)
    assert not (await state(ctx, first)).held
    assert (await invoice(ctx, service, choice)).reference
