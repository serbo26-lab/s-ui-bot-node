"""Local-only and mixed access with synthetic panel observations."""

import pytest

from sui_bot import local_access
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.integrations.panel.native.listeners import parse
from sui_bot.orders.models import OrderKind
from tests.support.telegram_app import create_harness
from tests.test_batch_settlement import Fleet, drain, prepare, settle
from tests.test_catalog_browser import directory
from tests.test_trial_settings_ui import settings
from tests.trial_fixtures import issuance as issuance
from tests.trial_fixtures import offer


async def listeners():
    return parse(
        {
            "localCredentialTypes": ["vless"],
            "inbounds": [
                {"id": i, "tag": f"Listener {i}", "type": "vless", "enable": i != 10}
                for i in range(1, 11)
            ],
        }
    )


def setup_panel(panel):
    panel.listeners = listeners
    panel.settings.conditional_client_writes = True
    panel.group = panel.group.model_copy(update={"node_ids": (), "compatible": False})


async def select(db, key, identifier):
    async with db.transaction() as conn:
        await local_access.save(
            conn, "primary", key, 0, {identifier: ("vless", f"Listener {identifier}")}
        )


async def test_local_only_commerce(issuance):
    ctx = issuance
    await prepare(ctx)
    setup_panel(ctx.panel)
    await select(ctx.database, "plan:example", 1)
    await select(ctx.database, "plan:second", 2)
    await settle(ctx, 101, OrderKind.PURCHASE, None)
    await drain(ctx)
    card = ctx.panel.cards[0]
    assert card["inbounds"] == [1]
    assert card["ensureLocalCredentials"]
    card.update(up=8, down=2, remark="Manual", guarded_write=True)
    await settle(ctx, 101, OrderKind.RENEW, card["id"])
    await drain(ctx)
    assert card["inbounds"] == [1]
    await settle(ctx, 101, OrderKind.CHANGE, card["id"])
    await drain(ctx)
    assert card["inbounds"] == [2]
    assert (card["remark"], card["up"], card["down"]) == ("Manual", 8, 2)


async def test_disabled_listener_fails_closed(issuance):
    setup_panel(issuance.panel)
    await select(issuance.database, "trial", 10)
    with pytest.raises(GroupUnavailable):
        await issuance.service.issue(100)
    assert not issuance.panel.cards


async def test_ui_trial_and_existing_access(tmp_path):
    panel = Fleet()
    setup_panel(panel)
    app = await create_harness(tmp_path, panel=panel)
    try:
        await offer(app.database, "example")
        await directory(app)
        await app.click("offer_0")
        await app.click("locals")
        await app.click("pick_1")
        await app.click("save")
        await app.click("back")
        await settings(app)
        await app.click("locals")
        await app.click("next")
        await app.click("pick_9")
        await app.click("save")
        await app.text("/trial")
        await app.click("issue")
        card = panel.cards[0]
        assert card["inbounds"] == [9]
        card.update(remark="", guarded_write=True)
        await settings(app)
        await app.click("locals")
        await app.click("clear")
        await app.click("save")
        async with app.database.connect() as conn:
            assert 9 in (await local_access.read(conn, "primary", "trial")).items
        await app.click("pick_2")
        await app.click("save")
        await app.click("review")
        assert card["inbounds"] == [9]
        await app.click("confirm")
        assert card["inbounds"] == [2]
    finally:
        await app.bot.session.close()


async def test_mixed_and_empty_selection(issuance):
    panel = issuance.panel
    panel.listeners = listeners
    await select(issuance.database, "trial", 1)
    grant = await issuance.service.issue(100)
    assert grant.target.local_ids == [1]
    assert grant.target.group == panel.group.name
    async with issuance.database.transaction() as conn:
        await local_access.save(conn, "primary", "trial", 1, {})
    assert await local_access.resolve(issuance.database, panel, "primary", "trial") == []
