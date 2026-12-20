"""One replaced invoice and its late confirmation may represent two genuine renewals."""

import asyncio
from datetime import timedelta

import pytest

from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.access.reversal import Corrections
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.storage.database import Database
from tests.test_access_lifecycle import DAY, STAMP, frame, selection
from tests.test_review_boundaries import issue
from tests.test_settlement import reconcile, state
from tests.trial_fixtures import issuance as issuance


async def invoice(ctx, service, choice):
    now = ctx.clock.now
    source = await frame(ctx.database, now)
    key, _ = await service.prepare(source, choice, now)
    order = await service.confirm(await frame(ctx.database, now, source.token), key, now)
    return await issue(ctx, order)


async def two_payments(ctx, *, acknowledged=True, cycle=True, changed=False):
    service, _, _, review = await selection(
        ctx, "renew", acknowledged=acknowledged, group="Synthetic group"
    )
    if cycle:
        ctx.panel.cards[0].update(nextReset=STAMP + 4 * DAY)
    else:
        ctx.panel.cards[0].update(autoReset=False, resetDays=0, nextReset=0)
        async with ctx.database.transaction() as conn:
            await conn.execute("UPDATE catalog_periods SET reset_days=NULL,auto_reset=0")
    previous = await invoice(ctx, service, review.choice)
    await reconcile(ctx, previous, "CANCELED")
    ctx.clock.now += timedelta(seconds=30)
    if changed:
        async with ctx.database.transaction() as conn:
            await conn.execute(
                "UPDATE catalog_periods SET quota_bytes=500,days=10,price_minor=20000"
            )
    replacement = await invoice(ctx, service, review.choice)
    await reconcile(ctx, replacement)
    ctx.clock.now += timedelta(hours=1)
    await reconcile(ctx, previous)
    assert previous.order.id != replacement.order.id
    assert (
        previous.reference.expected.transaction_id != replacement.reference.expected.transaction_id
    )
    return previous, replacement


async def apply(ctx, invoice):
    worker = AccessWorker(Database(ctx.database.path), ctx.panel, "primary", lambda: ctx.clock.now)
    return await worker.apply(invoice.order.id)


@pytest.mark.parametrize("cycle", [True, False])
@pytest.mark.parametrize("reverse", [True, False])
async def test_two_independent_receipts_add_both_periods_once_after_restart(
    issuance, cycle, reverse
):
    ctx = issuance
    first, second = await two_payments(ctx, cycle=cycle)
    if reverse:
        first, second = second, first
    original = ctx.panel.cards[0].copy()
    await apply(ctx, first)
    ctx.panel.cards[0]["up"] += 111
    for _ in range(2):
        for item in (second, first):
            assert (await apply(ctx, item)).phase == "applied"
            saved = await state(ctx, item)
            assert saved.receipt
            assert saved.obligation
            assert not saved.held
    assert len(ctx.panel.writes) == 2
    latest = ctx.panel.cards[0]
    assert latest["expiry"] == original["expiry"] + 60 * DAY
    assert latest["volume"] == (1000 if cycle else 3000)
    assert latest["up"] == original["up"] + 111
    for key in ("id", "name", "config", "links", "remark", "inbounds", "totalUp", "nextReset"):
        assert latest[key] == original[key]


@pytest.mark.parametrize(
    "change",
    [
        {"expiry": STAMP + 80 * DAY},
        {"volume": 999},
        {"name": "manual"},
        {"desc": "TGID=101 PLAN=example"},
        {"group": "other"},
        {"up": 1},
        {"totalUp": 90},
        {"enable": False},
        {"createdAt": 3},
    ],
)
async def test_newer_manual_state_is_not_a_valid_predecessor(issuance, change):
    first, second = await two_payments(issuance)
    await apply(issuance, first)
    card = issuance.panel.cards[0]
    card.update(change)
    expected = card.copy()
    with pytest.raises(ApplicationUnavailable):
        await apply(issuance, second)
    assert card == expected
    assert not (await state(issuance, second)).application
    assert len(issuance.panel.writes) == 1


@pytest.mark.parametrize("case", ["unknown", "changed", "dispute", "first_refund", "last_refund"])
async def test_only_compatible_and_undisputed_settlements_can_compose(issuance, case):
    ctx = issuance
    first, second = await two_payments(
        ctx, acknowledged=case != "unknown", changed=case == "changed"
    )
    await apply(ctx, first)
    ctx.clock.now += timedelta(hours=6)
    if case.endswith("refund"):
        selected = first if case == "first_refund" else second
        await reconcile(ctx, selected, "CHARGEBACKED", refundedAmount=100)
    if case == "dispute":
        await reconcile(ctx, first, "DISPUTED")
    with pytest.raises(ApplicationUnavailable):
        await apply(ctx, second)
    assert len(ctx.panel.writes) == 1
    assert not (await state(ctx, second)).application
    assert (await state(ctx, second)).refunded_before_service == (case == "last_refund")


@pytest.mark.parametrize("last", [True, False])
async def test_reversal_does_not_remove_another_renewal(issuance, last):
    ctx = issuance
    first, second = await two_payments(ctx, cycle=False)
    before = ctx.panel.cards[0].copy()
    await apply(ctx, first)
    await apply(ctx, second)
    ctx.clock.now += timedelta(hours=6)
    await reconcile(ctx, second if last else first, "CHARGEBACKED", refundedAmount=100)
    for _ in range(2):
        await Corrections(Database(ctx.database.path), ctx.panel, "primary").scan()
    assert len(ctx.panel.writes) == (3 if last else 2)
    assert ctx.panel.cards[0]["expiry"] == before["expiry"] + (30 if last else 60) * DAY
    assert ctx.panel.cards[0]["volume"] == (2000 if last else 3000)


async def test_preflight_read_before_peer_commit_never_burns_a_send_claim(issuance):
    ctx = issuance
    first, second = await two_payments(ctx)
    ready, resume = asyncio.Event(), asyncio.Event()
    real = ctx.panel.client

    async def delayed(identifier):
        observed = await real(identifier)
        ready.set()
        await resume.wait()
        return observed

    ctx.panel.client = delayed
    task = asyncio.create_task(apply(ctx, second))
    try:
        await asyncio.wait_for(ready.wait(), 10)
        ctx.panel.client = real
        await apply(ctx, first)
    finally:
        resume.set()
    with pytest.raises(ApplicationUnavailable):
        await task
    assert not (await state(ctx, second)).application
    assert (await apply(ctx, second)).phase == "applied"
    assert len(ctx.panel.writes) == 2


async def reviewed_cycle(ctx, due, enabled):
    service, _, _, review = await selection(
        ctx, "renew", acknowledged=True, group="Synthetic group"
    )
    ctx.panel.cards[0].update(nextReset=STAMP + due, enable=enabled)
    selected = await invoice(ctx, service, review.choice)
    ctx.clock.now += timedelta(seconds=30)
    await reconcile(ctx, selected)
    return selected


def native_reset(card):
    card.update(
        enable=True,
        nextReset=STAMP + 20 + 30 * DAY,
        totalUp=card["up"] + card["totalUp"],
        totalDown=card["down"] + card["totalDown"],
        up=17,
        down=19,
    )


@pytest.mark.parametrize("due", [-10, 0, 10])
@pytest.mark.parametrize("enabled", [False, True])
async def test_cycle_advanced_after_checkout_keeps_current_usage(issuance, due, enabled):
    selected = await reviewed_cycle(issuance, due, enabled)
    native_reset(issuance.panel.cards[0])
    before = issuance.panel.cards[0].copy()
    for _ in range(2):
        result = await apply(issuance, selected)
        assert not result.target.reset
        assert result.phase == "applied"
    after = issuance.panel.cards[0]
    for key in ("nextReset", "up", "down", "totalUp", "totalDown", "name"):
        assert after[key] == before[key]
    assert after["expiry"] == before["expiry"] + 30 * DAY


@pytest.mark.parametrize(
    "change",
    [
        {"totalUp": 54},
        {"totalDown": 76},
        {"enable": False},
        {"expiry": STAMP + 29 * DAY},
        {"nextReset": STAMP + 20 * DAY},
        {"nextReset": STAMP + 31 * DAY},
    ],
)
async def test_conflicting_cycle_evidence_cannot_authorize_a_native_edit(issuance, change):
    selected = await reviewed_cycle(issuance, 10, False)
    native_reset(issuance.panel.cards[0])
    issuance.panel.cards[0].update(change)
    with pytest.raises(ApplicationUnavailable):
        await apply(issuance, selected)
    assert not issuance.panel.writes
    assert (await state(issuance, selected)).held


async def test_due_cycle_not_advanced_by_panel_is_reset_once(issuance):
    selected = await reviewed_cycle(issuance, 10, True)
    for _ in range(2):
        result = await apply(issuance, selected)
        assert result.target.reset
        assert result.target.scheduled_reset == STAMP + 10
        assert result.phase == "applied"
    after = issuance.panel.cards[0]
    assert after["nextReset"] == STAMP + 30 + 30 * DAY
    assert (after["up"], after["down"], after["totalUp"], after["totalDown"]) == (0, 0, 55, 77)
    assert len(issuance.panel.writes) == 1


@pytest.mark.parametrize("reverse", [True, False])
async def test_two_frozen_prices_and_additive_quotas_survive_catalog_changes(issuance, reverse):
    ctx = issuance
    first, second = await two_payments(ctx, cycle=False, changed=True)
    before = ctx.panel.cards[0].copy()
    assert first.reference.expected.amount_minor == 10000
    assert second.reference.expected.amount_minor == 20000
    for item in (second, first) if reverse else (first, second):
        assert (await apply(ctx, item)).phase == "applied"
    after = ctx.panel.cards[0]
    assert after["expiry"] == before["expiry"] + 40 * DAY
    assert after["volume"] == before["volume"] + 1500
    assert after["up"] == before["up"]
    assert after["down"] == before["down"]


async def three_receipts(ctx):
    service, _, _, review = await selection(
        ctx, "renew", group="Synthetic group", acknowledged=True
    )
    ctx.panel.cards[0].update(nextReset=STAMP + 4 * DAY)
    orders = []
    for _ in range(2):
        pending = await invoice(ctx, service, review.choice)
        orders.append(pending)
        await reconcile(ctx, pending, "CANCELED")
        ctx.clock.now += timedelta(seconds=30)
    orders.append(await invoice(ctx, service, review.choice))
    ctx.clock.now += timedelta(hours=1)
    for item in reversed(orders):
        await reconcile(ctx, item)
    return orders


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 2, 0)])
async def test_three_independent_paid_renewals_extend_the_same_target_once(issuance, order):
    ctx = issuance
    invoices = await three_receipts(ctx)
    expiry = ctx.panel.cards[0]["expiry"]
    for index in order:
        assert (await apply(ctx, invoices[index])).phase == "applied"
        ctx.panel.cards[0]["up"] += 5
    for item in invoices:
        assert (await apply(ctx, item)).phase == "applied"
        assert (await state(ctx, item)).receipt
    assert len(ctx.panel.writes) == 3
    assert ctx.panel.cards[0]["expiry"] == expiry + 90 * DAY


@pytest.mark.parametrize("reason", ["disputed_first", "changed_usage", "replayed_old_read"])
async def test_chain_requires_each_receipt_and_contiguous_observations(issuance, reason):
    ctx = issuance
    first, second, last = await three_receipts(ctx)
    old = await ctx.panel.client(10)
    await apply(ctx, first)
    await apply(ctx, second)
    if reason == "disputed_first":
        ctx.clock.now += timedelta(hours=6)
        await reconcile(ctx, first, "DISPUTED")
    elif reason == "changed_usage":
        ctx.panel.cards[0]["totalUp"] += 9
    else:

        async def stale(identifier):
            return old

        ctx.panel.client = stale
    with pytest.raises(ApplicationUnavailable):
        await apply(ctx, last)
    assert not (await state(ctx, last)).application
    assert len(ctx.panel.writes) == 2


@pytest.mark.parametrize("event", ["completed", "review", "manual_edit"])
async def test_late_payment_after_a_reversed_step_checks_remaining_effects(issuance, event):
    ctx = issuance
    service, _, _, review = await selection(
        ctx, "renew", group="Synthetic group", acknowledged=True
    )
    ctx.panel.cards[0].update(nextReset=STAMP + 6 * DAY)
    expiry = ctx.panel.cards[0]["expiry"]
    invoices = []
    for _ in range(2):
        pending = await invoice(ctx, service, review.choice)
        invoices.append(pending)
        await reconcile(ctx, pending, "CANCELED")
        ctx.clock.now += timedelta(seconds=30)
    late, returned = invoices
    active = await invoice(ctx, service, review.choice)
    ctx.clock.now += timedelta(hours=1)
    for item in (active, returned):
        await reconcile(ctx, item)
        await apply(ctx, item)
    if event == "review":
        await reconcile(ctx, late)
    ctx.clock.now += timedelta(hours=6)
    await reconcile(ctx, returned, "CHARGEBACKED", refundedAmount=100)
    await Corrections(Database(ctx.database.path), ctx.panel, "primary").scan()
    if event != "review":
        assert ctx.panel.cards[0]["expiry"] == expiry + 30 * DAY
        await reconcile(ctx, late)
    if event == "manual_edit":
        ctx.panel.cards[0]["enable"] = False
    if event != "completed":
        with pytest.raises(ApplicationUnavailable):
            await apply(ctx, late)
        assert not (await state(ctx, late)).application
        assert len(ctx.panel.writes) == (2 if event == "review" else 3)
        return
    for _ in range(2):
        assert (await apply(ctx, late)).phase == "applied"
    assert ctx.panel.cards[0]["expiry"] == expiry + 60 * DAY
    assert len(ctx.panel.writes) == 4


@pytest.mark.parametrize("conflict", ["none", "manual", "stale", "rollback"])
async def test_late_payment_after_a_new_independently_reviewed_renewal(issuance, conflict):
    ctx = issuance
    service, _, _, review = await selection(
        ctx, "renew", group="Synthetic group", acknowledged=True
    )
    ctx.panel.cards[0].update(nextReset=STAMP + 4 * DAY)
    expiry = ctx.panel.cards[0]["expiry"]
    original = ctx.panel.cards[0].copy()
    initial = await ctx.panel.client(10)
    late = await invoice(ctx, service, review.choice)
    await reconcile(ctx, late, "CANCELED")
    ctx.clock.now += timedelta(seconds=30)
    first = await invoice(ctx, service, review.choice)
    await reconcile(ctx, first)
    await apply(ctx, first)
    ctx.clock.now += timedelta(seconds=30)
    if conflict == "manual":
        ctx.panel.cards[0]["expiry"] -= 500
    async with ctx.database.transaction() as conn:
        await conn.execute("UPDATE renewal_policy SET days=120")
    second = await invoice(ctx, service, review.choice)
    await reconcile(ctx, second)
    await apply(ctx, second)
    ctx.clock.now += timedelta(hours=1)
    await reconcile(ctx, late)
    if conflict == "rollback":
        ctx.panel.cards[0].update(original)
    if conflict == "stale":
        real = ctx.panel.client

        async def stale(identifier):
            return initial

        ctx.panel.client = stale
        with pytest.raises(ApplicationUnavailable):
            await apply(ctx, late)
        assert not (await state(ctx, late)).application
        ctx.panel.client = real
    if conflict in {"manual", "rollback"}:
        with pytest.raises(ApplicationUnavailable):
            await apply(ctx, late)
        assert not (await state(ctx, late)).application
        assert len(ctx.panel.writes) == 2
        return
    for _ in range(2):
        assert (await apply(ctx, late)).phase == "applied"
    assert ctx.panel.cards[0]["expiry"] == expiry + 90 * DAY
    assert len(ctx.panel.writes) == 3


@pytest.mark.parametrize("opened_at_review", [True, False])
async def test_usage_already_open_before_reset_job_preserves_both_directions(
    issuance, opened_at_review
):
    ctx = issuance
    service, _, _, review = await selection(
        ctx, "renew", acknowledged=True, group="Synthetic group"
    )
    card = ctx.panel.cards[0]
    card.update(nextReset=STAMP + (-10 if opened_at_review else 10), enable=True)
    opened = {"up": 17, "down": 19, "totalUp": 55, "totalDown": 77, "usageCycleOpen": True}
    if opened_at_review:
        card.update(opened)
    selected = await invoice(ctx, service, review.choice)
    card.update(opened)
    ctx.clock.now += timedelta(seconds=30)
    await reconcile(ctx, selected)
    for _ in range(2):
        result = await apply(ctx, selected)
        assert not result.target.reset
        assert result.phase == "applied"
    after = ctx.panel.cards[0]
    assert after["nextReset"] == STAMP + 30 + 30 * DAY
    assert after["expiry"] == card["expiry"] + 30 * DAY
    assert (after["up"], after["down"], after["totalUp"], after["totalDown"]) == (17, 19, 55, 77)
    assert len(ctx.panel.writes) == 1


async def test_review_in_open_period_survives_schedule_only_advance(issuance):
    ctx = issuance
    service, _, _, review = await selection(
        ctx, "renew", acknowledged=True, group="Synthetic group"
    )
    card = ctx.panel.cards[0]
    card.update(
        nextReset=STAMP - 10,
        enable=True,
        up=17,
        down=19,
        totalUp=55,
        totalDown=77,
        usageCycleOpen=True,
    )
    selected = await invoice(ctx, service, review.choice)
    card.update(nextReset=STAMP + 20 + 30 * DAY, usageCycleOpen=False)
    ctx.clock.now += timedelta(seconds=30)
    await reconcile(ctx, selected)
    result = await apply(ctx, selected)
    assert not result.target.reset
    assert result.phase == "applied"
    assert ctx.panel.cards[0]["up"] == 17
