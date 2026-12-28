"""Offline WARP policy and entitlement checks with synthetic identities."""

import json
from unittest.mock import AsyncMock
from urllib.parse import parse_qs

import httpx
import pytest

from sui_bot import warp_access
from sui_bot.catalog.binding.maintenance import preserve
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.trial_conversion import EditableTrial, edit_wire
from sui_bot.integrations.panel.native.warp import parse
from sui_bot.local_batch import LocalBatch
from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.access.reversal import Corrections
from sui_bot.orders.models import OrderKind
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.native_panel_fixtures import detail, envelope
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.telegram_app import create_harness
from tests.test_access_lifecycle import selection
from tests.test_batch_settlement import Fleet, drain, prepare, settle
from tests.test_catalog_browser import directory
from tests.test_catalog_publication import catalog as catalog
from tests.test_commercial_runtime import runtime
from tests.test_native_paid_application import fund, order_for
from tests.test_purchase_checkout import checkout as checkout
from tests.test_service_corrections import refund, state
from tests.test_trial_settings_ui import settings
from tests.trial_fixtures import NOW, offer
from tests.trial_fixtures import issuance as issuance

TAGS = {i: f"Profile {i}" for i in range(1, 10)}


def support(panel):
    panel.warp_profiles = AsyncMock(return_value=TAGS.copy())
    panel.settings.conditional_client_writes = True


async def select(db, scope, ids, key="primary", revision=0):
    async with db.transaction() as conn:
        await warp_access.save(conn, key, scope, revision, {i: ("warp", TAGS[i]) for i in ids})


async def test_inventory_uses_only_public_profile_id_and_tag(native_settings):
    def handle(request):
        assert request.method == "GET"
        assert request.url.path.endswith("/apiv2/warp/profiles")
        return httpx.Response(
            200,
            json=envelope(
                {"profiles": [{"id": 7, "tag": "One", "options": {"ignored": True}}], "servers": []}
            ),
        )

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as client:
        assert await client.warp_profiles() == {7: "One"}


@pytest.mark.parametrize(
    "rows", [None, [{"id": 0, "tag": "A"}], [{"id": 1, "tag": " "}], [{"id": 1, "tag": "A"}] * 2]
)
def test_bad_inventory(rows):
    with pytest.raises(PanelError):
        parse({"profiles": rows})


async def test_paid_access_preserves_manual_assignments_and_leaves_renewal_alone(issuance):
    ctx = issuance
    await prepare(ctx)
    support(ctx.panel)
    await select(ctx.database, "plan:example", [1, 2])
    await select(ctx.database, "plan:second", [2, 3])
    await settle(ctx, 101, OrderKind.PURCHASE, None)
    await drain(ctx)
    card = ctx.panel.cards[0]
    assert card["warp_profiles"] == [1, 2]
    card.update(up=8, down=2, remark="Manual", guarded_write=True, warp_profiles=[9, 1, 2])
    ctx.panel.warp_profiles.reset_mock()
    await settle(ctx, 101, OrderKind.RENEW, card["id"])
    await drain(ctx)
    ctx.panel.warp_profiles.assert_not_awaited()
    assert ctx.panel.writes[-1].warp is None
    assert card["warp_profiles"] == [9, 1, 2]
    await settle(ctx, 101, OrderKind.CHANGE, card["id"])
    await drain(ctx)
    assert card["warp_profiles"] == [2, 3, 9]
    assert (card["remark"], card["up"], card["down"]) == ("Manual", 8, 2)
    async with ctx.database.connect() as conn:
        current = await ctx.panel.client(card["id"])
        assert await warp_access.owned(conn, "primary", current) == {2, 3}
        assert not await warp_access.owned(conn, "other", current)
        assert not await warp_access.owned(
            conn, "primary", current.model_copy(update={"name": "Reused"})
        )


async def test_trial_conversion_reuses_card_and_reconciles_paid_selection(checkout):
    panel, application, trials = runtime(checkout)
    support(panel)
    await select(checkout.database, "trial", [1], "panel-one")
    await select(checkout.database, "plan:example", [2], "panel-one")
    grant = await trials.issue(100)
    card = panel.cards[0]
    assert card["warp_profiles"] == [1]
    card.update(remark="", guarded_write=True, warp_profiles=[1, 8])

    async def convert(expected, target):
        source = EditableTrial.model_validate(card)
        assert expected.can_convert(source, target)
        card.update(edit_wire(source, target))

    panel.convert_trial = AsyncMock(side_effect=convert)
    order = await order_for(checkout)
    await fund(checkout, order)
    for _ in range(2):
        result = await application.run(order.id, order.customer_ref)
        assert result.client_id == grant.client_id
        assert result.phase == "applied"
    assert card["warp_profiles"] == [2, 8]
    panel.convert_trial.assert_awaited_once()


async def test_stale_profile_blocks_issue_and_stale_editor_cannot_overwrite(issuance):
    support(issuance.panel)
    await select(issuance.database, "trial", [1])
    issuance.panel.settings.conditional_client_writes = False
    with pytest.raises(GroupUnavailable):
        await issuance.service.issue(100)
    issuance.panel.warp_profiles.assert_not_awaited()
    issuance.panel.settings.conditional_client_writes = True
    issuance.panel.warp_profiles.return_value[1] = "Changed"
    with pytest.raises(GroupUnavailable):
        await issuance.service.issue(100)
    assert not issuance.panel.writes
    with pytest.raises(GroupUnavailable):
        await select(issuance.database, "trial", [2])


async def test_selection_and_separate_existing_client_confirmation(tmp_path):
    panel = Fleet()
    support(panel)
    app = await create_harness(tmp_path, panel=panel)
    try:
        await offer(app.database, "example")
        await directory(app)
        for action in ("offer_0", "warp", "pick_1", "save", "back"):
            await app.click(action)
        await settings(app)
        for action in ("warp", "next", "pick_9", "save"):
            await app.click(action)
        await app.text("/trial")
        await app.click("issue")
        card = panel.cards[0]
        assert card["warp_profiles"] == [9]
        card.update(remark="", guarded_write=True, warp_profiles=[9, 3])
        await settings(app)
        for action in ("warp", "clear", "pick_2", "pick_3", "save", "review"):
            await app.click(action)
        assert card["warp_profiles"] == [9, 3]
        await app.click("confirm")
        assert card["warp_profiles"] == [2, 3]
        async with app.database.connect() as conn:
            assert set((await warp_access.read(conn, "primary", "plan:example")).items) == {1}
        await settings(app)
        for action in ("warp", "clear", "save", "review", "confirm"):
            await app.click(action)
        assert card["warp_profiles"] == [3]
    finally:
        await app.bot.session.close()


async def test_existing_paid_review_is_invalidated_by_a_manual_change(issuance):
    ctx = issuance
    await prepare(ctx)
    support(ctx.panel)
    await settle(ctx, 101, OrderKind.PURCHASE, None)
    await drain(ctx)
    card = ctx.panel.cards[0]
    assert "warp_profiles" not in card
    card.update(remark="", guarded_write=True, warp_profiles=[])
    await select(ctx.database, "plan:example", [2])
    batch = LocalBatch(ctx.database, ctx.panel, warp=True)
    scope = "plan:example"
    review = await batch.review(scope)
    assert len(review.cards) == 1
    card["warp_profiles"] = [3]
    revised = await batch.review(scope)
    with pytest.raises(GroupUnavailable):
        await batch.apply(scope, revised, review.signature, 1)
    assert await batch.apply(scope, review, review.signature, 1) == 0
    assert card["warp_profiles"] == [3]
    review = await batch.review(scope)
    assert await batch.apply(scope, review, review.signature, 1) == 1
    assert card["warp_profiles"] == [2, 3]
    assert not (await batch.review(scope)).cards


@pytest.mark.parametrize("manual_change", [False, True])
async def test_refund_restores_only_the_proven_profile_set(issuance, manual_change):
    db, panel = issuance.database, issuance.panel
    support(panel)
    await select(db, "plan:second", [2])
    service, view, key, _ = await selection(
        issuance, "change", price=13000, acknowledged=True, group="Synthetic group"
    )
    panel.cards[0]["warp_profiles"] = [3]
    order = await service.confirm(view, key, NOW)
    await fund(issuance, order)
    await AccessWorker(db, panel, "primary", lambda: NOW).scan()
    assert panel.cards[0]["warp_profiles"] == [2, 3]
    await refund(db, order, NOW)
    if manual_change:
        panel.cards[0]["warp_profiles"].append(4)
    await Corrections(db, panel, "primary").scan()
    assert await state(db, order) == ("review" if manual_change else "corrected")
    assert panel.cards[0]["warp_profiles"] == ([2, 3, 4] if manual_change else [3])
    async with db.connect() as conn:
        assert await warp_access.owned(conn, "primary", await panel.client(10)) == (
            {2} if manual_change else set()
        )


async def test_upgrade_does_not_infer_ownership(tmp_path, monkeypatch):
    db = Database(tmp_path / "old.sqlite")
    with monkeypatch.context() as legacy:
        legacy.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:74])
        await migrations.migrate(db)
    await migrations.migrate(db)
    await migrations.migrate(db)
    card = EditableTrial.model_validate(
        detail(remark="", inbounds=[], warp_profiles=[3], guarded_write=True)
    )
    async with db.transaction() as conn:
        assert not (await warp_access.read(conn, "primary", "trial")).revision
        assert await warp_access.plan(conn, "primary", [], card) is None
        for changes in (
            {"guarded_write": False},
            {"warp_profiles": None},
            {"warp_profiles": [3, 3]},
        ):
            invalid = card.model_copy(update=changes)
            with pytest.raises(GroupUnavailable):
                await warp_access.plan(conn, "primary", [1], invalid)
        assignment = await warp_access.plan(conn, "primary", [2], card)
        assert assignment.after == [2, 3]
        await warp_access.remember(conn, "primary", card, assignment)
        assert not await warp_access.owned(conn, "primary", card)


async def test_clear_last_managed_profile_sends_explicit_empty_list(native_settings, tmp_path):
    settings = native_settings.model_copy(update={"conditional_client_writes": True})
    card = detail(remark="", inbounds=[3], warp_profiles=[1], up=0, down=0)
    writes = []

    def endpoint(request):
        if request.method == "GET":
            return httpx.Response(200, json=envelope({"client": card, "revision": "a" * 64}))
        assert request.url.path.endswith("/saveClientIfCurrent")
        writes.append(parse_qs(request.content.decode()))
        return httpx.Response(200, json=envelope(True))

    db = Database(tmp_path / "clear.sqlite")
    await migrations.migrate(db)
    async with NativePanelClient(settings, transport=httpx.MockTransport(endpoint)) as panel:
        current = await panel.client(card["id"])
        async with db.transaction() as conn:
            await warp_access.remember(
                conn, "primary", current, await warp_access.plan(conn, "primary", [1], None)
            )
            change = await warp_access.plan(conn, "primary", [], current)
        target = preserve(current, current.group).model_copy(update={"warp": change})
        assert not target.applied(current)
        await panel.edit_access(target)
        card["warp_profiles"] = [1, 4]
        with pytest.raises(PanelError):
            await panel.edit_access(target)
    assert len(writes) == 1
    assert writes[0]["revision"] == ["a" * 64]
    (row,) = json.loads(writes[0]["data"][0])
    assert row["warp_profiles"] == []
    assert row["preserveTraffic"]
    assert row["inbounds"] == [3]
    assert set(row).isdisjoint({"warp", "config", "links", "direct_nodes", "enable"})
