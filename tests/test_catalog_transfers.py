"""Reviewed native moves preserve clients unrelated to a given plan."""

from datetime import UTC, datetime

import pytest

from sui_bot.catalog.binding.maintenance import Maintenance
from sui_bot.catalog.binding.models import GroupChanged, GroupUnavailable
from sui_bot.catalog.binding.transfers import Transfers
from sui_bot.integrations.panel.errors import PanelCommandOutcomeUnknown, PanelError
from sui_bot.integrations.panel.native.trial_conversion import EditableTrial
from sui_bot.navigation.models import ViewState
from sui_bot.navigation.repository import NavigationRepository
from tests.native_panel_fixtures import detail
from tests.native_panel_fixtures import native_settings as native_settings
from tests.test_catalog_visibility_browser import setup as setup
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


async def frame(db, plan):
    nav = NavigationRepository(db)
    opts = {"now": NOW, "administrator": True}
    view = await nav.create(
        1,
        1,
        ViewState(route="admin.catalog.transfer", params=plan.model_dump(), actions={"save": {}}),
        requires_admin=True,
        **opts,
    )
    await nav.bind(view.token, 1, 1, 42, **opts)
    return await nav.origin(view.token, 1, 1, **opts)


def configure(panel):
    panel.group = panel.group.model_copy(update={"name": "Destination"})

    async def lost(edit):
        original = panel.cards[0]
        wire = edit.wire(EditableTrial.model_validate(original))
        panel.writes.append(edit)
        # Request-only fields are consumed by the native save, never persisted.
        assert wire.pop("preserveTraffic") is True
        panel.cards[0] = original | wire
        raise PanelCommandOutcomeUnknown()

    panel.edit_access = lost


async def move(issuance, zero=False):
    db, panel = issuance.database, issuance.panel
    panel.cards = [
        detail(
            desc="note TGID=100 PLAN=example",
            expiry=1,
            enable=False,
            remark="keep",
            inbounds=[3],
            up=0,
            down=0 if zero else 10,
        ),
        detail(id=11, name="unrelated", desc="TGID=101 PLAN=other"),
    ]
    configure(panel)
    ops = Transfers(db, panel, "primary")
    plan, *_ = await ops.inventory("example", 2, "Destination")
    assert plan.affected == 1
    return ops, plan, await frame(db, plan)


async def phases(db):
    async with (
        db.connect() as conn,
        conn.execute("SELECT phase FROM access_maintenance ORDER BY id") as cur,
    ):
        return [r[0] for r in await cur.fetchall()]


async def test_move_reconciles_disabled_expired_marker_once(issuance):
    db, panel = issuance.database, issuance.panel
    ops, plan, view = await move(issuance)
    original, unrelated = panel.cards
    await ops.approve(view, plan, NOW)
    with pytest.raises(GroupUnavailable):
        await ops.approve(view, plan, NOW)
    for _ in range(2):
        await Maintenance(db, panel, "primary").scan()
    assert await phases(db) == ["done"]
    assert panel.cards == [original | {"group": "Destination"}, unrelated]
    assert len(panel.writes) == 1


async def test_refuse_stale_review_and_recheck_after_approval(issuance):
    ops, plan, view = await move(issuance)
    original = issuance.panel.cards[0]
    issuance.panel.cards[0] = original | {"name": "changed"}
    with pytest.raises(GroupChanged):
        await ops.approve(view, plan, NOW)
    issuance.panel.cards[0] = original
    await ops.approve(view, plan, NOW)
    issuance.panel.cards[0] = original | {"desc": "TGID=200 PLAN=example"}
    await Maintenance(issuance.database, issuance.panel, "primary").scan()
    assert await phases(issuance.database) == ["review"]
    assert not issuance.panel.writes


async def test_no_preserving_route_prevents_move(issuance):
    ops, plan, view = await move(issuance, True)
    with pytest.raises(GroupUnavailable):
        await ops.approve(view, plan, NOW)
    assert not await phases(issuance.database)


async def test_invalid_legacy_price_cannot_silently_move_an_existing_trial(issuance):
    from sui_bot.trials import basis
    from tests.trial_fixtures import offer

    db, panel = issuance.database, issuance.panel
    issuance.clock.now = datetime.now(UTC)
    await issuance.service.issue(100)
    panel.cards[0].update(up=10, enable=False, remark="retained")
    original = panel.cards[0].copy()
    await offer(db, "another", price=12000)
    configure(panel)
    async with db.transaction() as conn:
        await conn.execute("UPDATE catalog_periods SET price_minor=99 WHERE offer_key='example'")
        await conn.execute(
            "UPDATE catalog_native_group_bindings SET group_name='Destination' "
            "WHERE offer_key='another'"
        )
        assert (await basis.select(conn, "primary")).offer.key == "another"
    await Maintenance(db, panel, "primary").scan()
    assert panel.cards == [original]
    assert not await phases(db)


async def test_current_trial_inherits_only_changed_basis(issuance):
    db, panel = issuance.database, issuance.panel
    issuance.clock.now = datetime.now(UTC)
    await issuance.service.issue(100)
    panel.cards[0].update(up=10, enable=False, remark="retained")
    original = panel.cards[0]
    configure(panel)
    async with db.transaction() as conn:
        await conn.execute("UPDATE catalog_native_group_bindings SET group_name='Destination'")
    for _ in range(2):
        await Maintenance(db, panel, "primary").scan()
    assert await phases(db) == ["done"]
    assert panel.cards[0] == original | {"group": "Destination"}
    assert len(panel.writes) == 2


async def test_confirm_from_published_offer(setup):
    app, server, _ = setup
    await app.click("publish")
    await app.click("save")
    server.names.append("Destination")
    server.change(1, nodes=(2,))
    await app.click("transfer")
    await app.click("group_0")
    assert (await app.view()).state.route == "admin.catalog.transfer"
    await app.click("back")
    await app.click("group_0")
    await app.click("save")
    async with (
        app.database.connect() as conn,
        conn.execute("SELECT new_group FROM binding_transfers") as cur,
    ):
        assert (await cur.fetchone())[0] == "Destination"


async def test_retention_inventory_requires_recorded_expiry_and_never_deletes(issuance):
    from datetime import timedelta

    from sui_bot.trials.history import TrialHistory
    from sui_bot.trials.reading import TrialReads
    from sui_bot.trials.retention import inventory

    db, panel = issuance.database, issuance.panel
    await issuance.service.issue(100)
    source = TrialReads(db, panel, "primary")
    now = NOW + timedelta(days=100)
    assert (await inventory(source, now)).guarded == 1
    await TrialHistory(db, panel, "primary").observe(now=now)
    assert (await inventory(source, now)).eligible == 1
    panel.cards[0]["desc"] = "TGID=100 PLAN=example"
    assert (await inventory(source, now)).retained == 0
    assert len(panel.writes) == 1
    assert len(panel.cards) == 1


async def test_rejected_group_move_cannot_claim_a_matching_manual_move(issuance):
    db, panel = issuance.database, issuance.panel
    ops, plan, view = await move(issuance)
    await ops.approve(view, plan, NOW)

    async def concurrent(edit):
        panel.cards[0]["group"] = edit.group
        raise PanelError("client_identity_conflict", status=412)

    panel.edit_access = concurrent
    for _ in range(2):
        await Maintenance(db, panel, "primary").scan()
    assert await phases(db) == ["review"]
    assert not panel.writes
