"""A new manual pause needs a new, revision-bound operator decision."""

from datetime import timedelta

import pytest

from sui_bot.integrations.panel.native.changes import ResumeDecision
from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.access.pause import PauseConflict
from sui_bot.orders.application.models import ApplicationUnavailable
from tests.test_access_lifecycle import NOW, selection
from tests.test_late_renewals import invoice
from tests.test_settlement import reconcile, state
from tests.trial_fixtures import issuance as issuance


async def paid(ctx, kind, *, enabled=True):
    service, _, _, review = await selection(
        ctx, kind, price=13000, acknowledged=True, group="Synthetic group"
    )
    card = ctx.panel.cards[0]
    card.update(enable=enabled, guarded_write=True, save_revision="a" * 64)
    card.update(pause_version=None if enabled else "0")
    inv = await invoice(ctx, service, review.choice)
    await reconcile(ctx, inv)
    return inv


def worker(ctx, *, staff=False):
    return AccessWorker(
        ctx.database,
        ctx.panel,
        "primary",
        lambda: NOW,
        administrator=(lambda actor: actor == 1) if staff else None,
    )


@pytest.mark.parametrize("kind", ["renew", "change"])
@pytest.mark.parametrize("enabled", [True, False])
async def test_manual_pause_requires_new_decision_once(issuance, kind, enabled):
    ctx = issuance
    inv = await paid(ctx, kind, enabled=enabled)
    key = inv.order.id
    card = ctx.panel.cards[0]
    card.update(enable=False, pause_version="1", save_revision="b" * 64)
    automatic = worker(ctx)
    with pytest.raises(PauseConflict) as conflict:
        await automatic.apply(key)
    assert (await state(ctx, inv)).held
    assert not ctx.panel.writes
    decision = ResumeDecision(administrator=1, revision=conflict.value.revision)
    with pytest.raises(ApplicationUnavailable):
        await automatic.apply(key, resume=decision)
    staff = worker(ctx, staff=True)
    unauthorized = ResumeDecision(administrator=2, revision=decision.revision)
    with pytest.raises(ApplicationUnavailable):
        await staff.apply(key, resume=unauthorized)
    card.update(pause_version="2", save_revision="c" * 64)
    with pytest.raises(ApplicationUnavailable):
        await staff.apply(key, resume=decision)
    assert not ctx.panel.writes
    fresh = ResumeDecision(administrator=1, revision=card["save_revision"])
    final = await staff.apply(key, resume=fresh)
    assert final.phase == "applied"
    assert final.target.resume == fresh
    assert ctx.panel.cards[0]["enable"]
    assert not (await state(ctx, inv)).held
    ctx.panel.cards[0].update(enable=False, pause_version="3", save_revision="d" * 64)
    ctx.clock.now += timedelta(hours=7)
    await reconcile(ctx, inv)
    await automatic.apply(key)
    await staff.apply(key, resume=fresh)
    assert len(ctx.panel.writes) == 1
    assert not ctx.panel.cards[0]["enable"]


@pytest.mark.parametrize("kind", ["renew", "change"])
async def test_new_decision_cannot_approve_other_changes(issuance, kind):
    ctx = issuance
    inv = await paid(ctx, kind)
    card = ctx.panel.cards[0]
    card.update(enable=False, pause_version="1", save_revision="b" * 64, volume=777)
    worker_admin = worker(ctx, staff=True)
    with pytest.raises(ApplicationUnavailable) as caught:
        await worker_admin.apply(inv.order.id)
    assert not isinstance(caught.value, PauseConflict)
    decision = ResumeDecision(administrator=1, revision=card["save_revision"])
    with pytest.raises(ApplicationUnavailable):
        await worker_admin.apply(inv.order.id, resume=decision)
    assert not ctx.panel.writes
    assert (await state(ctx, inv)).held


async def test_only_confirmed_quota_pause_with_capacity_reopens(issuance):
    ctx = issuance
    inv = await paid(ctx, "change")
    card = ctx.panel.cards[0]
    card.update(enable=False, pause_version="1", save_revision="b" * 64, quota_paused=True)
    final = await worker(ctx).apply(inv.order.id)
    assert final.phase == "applied"
    assert final.target.resume is None
    assert ctx.panel.cards[0]["enable"]
    assert len(ctx.panel.writes) == 1


@pytest.mark.parametrize("kind", ["renew", "change"])
async def test_missing_pause_evidence_never_reopens_a_disabled_client(issuance, kind):
    ctx = issuance
    inv = await paid(ctx, kind, enabled=False)
    ctx.panel.cards[0].update(pause_version=None)
    automatic = worker(ctx)
    with pytest.raises(ApplicationUnavailable):
        await automatic.apply(inv.order.id)
    assert not ctx.panel.writes
    assert (await state(ctx, inv)).held


async def test_staff_retry_displays_separate_confirmation_and_back_preserves_hold(tmp_path):
    from types import SimpleNamespace

    from sui_bot.telegram.accounts.history import RESUME, STAFF_ENTRY
    from sui_bot.users.models import TelegramIdentity
    from sui_bot.users.repository import CustomerRepository
    from tests.support.telegram_app import create_harness
    from tests.trial_fixtures import Panel, offer

    panel = Panel()
    app = await create_harness(tmp_path, panel=panel, test_users=(100,))
    try:
        ctx = SimpleNamespace(database=app.database, panel=panel, clock=SimpleNamespace(now=NOW))
        await offer(ctx.database, "example")
        await CustomerRepository(ctx.database).observe(
            TelegramIdentity(telegram_id=100, username=None, first_name="Synthetic"), NOW
        )
        inv = await paid(ctx, "renew")
        panel.cards[0].update(enable=False, pause_version="1", save_revision="b" * 64)
        await app.text("/admin")
        for action in ("payments", "filter_problems", "order_0", "retry"):
            await app.click(action)
        assert (await app.view()).state.route == RESUME
        assert "отключена" in app.card_text()
        await app.click("back")
        assert (await app.view()).state.route == STAFF_ENTRY
        assert not panel.writes
        assert (await state(ctx, inv)).held
        await app.click("retry")
        save = app.button_data("save")
        await app.click("save")
        await app.click("save", data=save)
        assert len(panel.writes) == 1
        assert panel.writes[0].resume.administrator == 1
        assert not (await state(ctx, inv)).held
    finally:
        await app.bot.session.close()


async def test_finite_renewal_restores_quota_pause_once_and_keeps_usage(issuance):
    ctx = issuance
    service, _, _, review = await selection(
        ctx, "renew", acknowledged=True, group="Synthetic group"
    )
    async with ctx.database.transaction() as conn:
        await conn.execute("UPDATE catalog_periods SET reset_days=NULL,auto_reset=0")
    card = ctx.panel.cards[0]
    card.update(autoReset=False, resetDays=0, nextReset=0, enable=True, up=400, down=590)
    original = card["expiry"]
    inv = await invoice(ctx, service, review.choice)
    card.update(
        enable=False, down=600, pause_version="1", save_revision="b" * 64, quota_paused=True
    )
    await reconcile(ctx, inv)
    for _ in range(2):
        assert (await worker(ctx).apply(inv.order.id)).phase == "applied"
    after = ctx.panel.cards[0]
    assert len(ctx.panel.writes) == 1
    assert after["enable"]
    assert after["volume"] == 2000
    assert (after["up"], after["down"]) == (400, 600)
    assert after["expiry"] == original + 30 * 86400
