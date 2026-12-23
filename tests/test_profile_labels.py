"""Synthetic native clients and real dispatcher routes only."""

import pytest

from sui_bot import remarks
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.orders.models import OrderKind
from sui_bot.remark_batch import Updates
from tests.support.telegram_app import create_harness
from tests.test_batch_settlement import Fleet, drain, prepare, settle
from tests.test_catalog_browser import create
from tests.test_trial_settings_ui import settings
from tests.trial_fixtures import issuance as issuance
from tests.trial_fixtures import offer


async def put(db, scope, pattern):
    async with db.transaction() as conn:
        old = await remarks.read(conn, scope)
        assert await remarks.save(conn, old, pattern)
        assert not await remarks.save(conn, old, "stale")
        return await remarks.read(conn, scope)


async def test_editor(tmp_path):
    app = await create_harness(tmp_path)
    try:
        key = await create(app)
        await app.click("remark")
        await app.click("edit")
        await app.text("{bad}")
        await app.text("Brand {tariff} {suffix}")
        assert "Brand Synthetic offer" in app.card_text()
        await app.click("back")
        assert (await app.view()).state.params["key"] == key
        await settings(app)
        await app.click("remark")
        await app.click("edit")
        await app.text("Trial {suffix}")
        assert "Trial " in app.card_text()
        await app.click("clear")
        async with app.database.connect() as conn:
            assert (await remarks.read(conn, "trial")).pattern == ""
            assert (await remarks.read(conn, "plan:" + key)).pattern.startswith("Brand")
    finally:
        await app.bot.session.close()


async def test_paid_labels_and_manual_overrides(issuance):
    ctx = issuance
    await prepare(ctx)
    first = await put(ctx.database, "plan:example", "Plan {suffix}")
    await put(ctx.database, "plan:second", "Family")
    await settle(ctx, 101, OrderKind.PURCHASE, None)
    await drain(ctx)
    card = ctx.panel.cards[0]
    assert card["remark"] == first.render(card["name"])
    card.update(up=10, down=1, guarded_write=True)
    await put(ctx.database, "plan:example", "Updated")
    await settle(ctx, 101, OrderKind.RENEW, card["id"])
    await drain(ctx)
    assert card["remark"] == first.render(card["name"])
    await settle(ctx, 101, OrderKind.CHANGE, card["id"])
    await drain(ctx)
    assert card["remark"] == "Family"
    updates = Updates(ctx.database, ctx.panel)
    label = await put(ctx.database, "plan:second", "New")
    plan = await updates.review(label)
    assert len(plan.cards) == 1
    card["remark"] = "Manual"
    changed = await updates.review(label)
    assert changed.skipped == 1
    with pytest.raises(PanelError):
        await updates.apply(label, changed, plan.signature)
    assert await updates.apply(label, plan, plan.signature) == 0
    assert card["remark"] == "Manual"
    card["remark"] = "Family"
    assert await updates.apply(label, plan, plan.signature) == 1
    assert (card["remark"], card["up"], card["down"]) == ("New", 10, 1)
    clear = await put(ctx.database, "plan:second", "")
    batch = await updates.review(clear)
    assert await updates.apply(clear, batch, batch.signature) == 1
    assert card["remark"] == ""


async def test_review_and_confirm_trial_labels(tmp_path):
    panel = Fleet()
    panel.settings.conditional_client_writes = True
    app = await create_harness(tmp_path, panel=panel)
    try:
        await offer(app.database, "example")
        await app.text("/trial")
        await app.click("issue")
        card = panel.cards[0]
        card.update(remark="", guarded_write=True)
        await settings(app)
        await app.click("remark")
        await app.click("edit")
        await app.text("Preview")
        await app.click("review")
        assert not card["remark"]
        assert "confirm" in (await app.view()).state.actions
        await app.click("confirm")
        assert card["remark"] == "Preview"
        await app.click("return_label")
        await app.click("review")
        assert "confirm" not in (await app.view()).state.actions
    finally:
        await app.bot.session.close()
