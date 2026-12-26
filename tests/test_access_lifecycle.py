"""Existing paid clients need only marker ownership, including manually added cards."""

import pytest

from sui_bot.catalog.models import PeriodTerms
from sui_bot.integrations.panel.errors import PanelCommandOutcomeUnknown
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.integrations.panel.native.trial_conversion import EditableTrial
from sui_bot.navigation.models import ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.access.review import AccessReviews, Choice
from sui_bot.orders.access.terms import DAY, renewable, schedule
from sui_bot.orders.application.models import ApplicationPhase, ApplicationUnavailable
from sui_bot.orders.models import OrderKind
from sui_bot.payments.problems import statuses
from sui_bot.payments.reading.history import History, Mode
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.telegram.accounts.history import retryable
from tests.native_panel_fixtures import detail
from tests.test_native_paid_application import fund
from tests.trial_fixtures import NOW, offer
from tests.trial_fixtures import issuance as issuance

STAMP = int(NOW.timestamp())


def test_renewal_window_boundaries():
    assert renewable(STAMP + 30 * DAY, STAMP, 30)
    assert not renewable(STAMP + 30 * DAY + 1, STAMP, 30)
    assert not renewable(STAMP + 1, STAMP, 0)
    assert renewable(STAMP, STAMP, 0)
    assert renewable(STAMP - 1, STAMP, 0)
    assert not renewable(0, STAMP, 30)


@pytest.mark.parametrize(
    "old,new,quota,reset",
    [
        ("finite", "finite", 300, False),
        ("free", "free", 0, False),
        ("free", "finite", 200, True),
        ("cycle", "cycle", 200, False),
        ("cycle", "free", 0, True),
        ("finite", "cycle", 200, True),
    ],
)
def test_renewal_traffic(old, new, quota, reset):
    card = NativeClient.model_validate(
        detail(autoReset=old == "cycle", volume=0 if old == "free" else 100, nextReset=STAMP + 56)
    )
    terms = PeriodTerms(
        days=30,
        price_minor=100,
        auto_reset=new == "cycle",
        reset_days=31 if new == "cycle" else None,
        quota_bytes=None if new == "free" else 200,
    )
    volume, date, clears = schedule(card, terms, OrderKind.RENEW, STAMP, False)
    assert (volume, clears) == (quota, reset)
    if new == "cycle":
        assert date == (STAMP + 56 if old == "cycle" else STAMP + 31 * DAY)
    else:
        assert date == 0
    if old == new == "cycle":
        assert schedule(card, terms, OrderKind.RENEW, STAMP + 66, False) == (
            200,
            STAMP + 66 + 31 * DAY,
            True,
        )


async def frame(db, now, parent=None, actor=100):
    nav = NavigationRepository(db)
    view = await nav.create(
        actor,
        actor,
        ViewState(route="customer.action", actions={"confirm": {}}),
        now=now,
        parent_token=parent,
    )
    await nav.bind(view.token, actor, actor, 20, now=now)
    return await nav.origin(view.token, actor, actor, now=now)


async def selection(
    issuance,
    kind,
    *,
    price=10000,
    expiry=STAMP + 20 * DAY,
    group="Example Group",
    acknowledged=False,
):
    db, panel = issuance.database, issuance.panel
    await offer(db, "second", price=price)
    panel.cards = [
        detail(
            desc="note TGID=100 PLAN=example",
            group=group,
            expiry=expiry,
            nextReset=STAMP + 3000,
            volume=1000,
            enable=False,
            guarded_write=True,
            pause_version="0",
            save_revision="a" * 64,
            remark="preserve",
            inbounds=[3],
        )
    ]

    async def write(edit):
        original = panel.cards[0]
        wire = edit.wire(EditableTrial.model_validate(original))
        panel.writes.append(edit)
        assert wire.pop("preserveTraffic") is not edit.reset
        result = original | wire
        if not (wire["up"] or wire["down"]):
            result.update(
                totalUp=original["totalUp"] + original["up"],
                totalDown=original["totalDown"] + original["down"],
            )
        panel.cards = [result]
        if not acknowledged:
            raise PanelCommandOutcomeUnknown()

    panel.edit_access = write
    service = AccessReviews(db, panel, "primary", lambda actor: actor == 100)
    origin = await frame(db, NOW)
    choice = Choice(
        client_id=10,
        kind=kind,
        offer="example" if kind == "renew" else "second",
        period="period" if kind == "renew" or expiry <= STAMP else None,
    )
    request, plan = await service.prepare(origin, choice, NOW)
    return service, await frame(db, NOW, origin.token), request, plan


@pytest.mark.parametrize(
    "kind,price,expiry,charge",
    [
        ("renew", 10000, STAMP + 20 * DAY, 10000),
        ("renew", 10000, STAMP - 10, 10000),
        ("change", 10000, STAMP + 20 * DAY, 0),
        ("change", 13000, STAMP + 20 * DAY, 2000),
        ("change", 12000, 0, 12000),
        ("change", 12000, STAMP - 1, 12000),
    ],
)
async def test_absolute_target_recovered_after_lost_reply(issuance, kind, price, expiry, charge):
    service, view, key, plan = await selection(issuance, kind, price=price, expiry=expiry)
    order = await service.confirm(view, key, NOW)
    assert await service.confirm(view, key, NOW) == order
    assert order.snapshot.charge.amount_minor == charge
    if charge:
        await fund(issuance, order)
    for _ in range(2):
        await AccessWorker(issuance.database, issuance.panel, "primary", lambda: NOW).scan()
    assert len(issuance.panel.writes) == 1
    value = await FinancialOrders(issuance.database).get(order.id, order.customer_ref)
    assert value.application.phase == ApplicationPhase.APPLIED
    assert bool(value.receipt) == bool(charge)
    from zoneinfo import ZoneInfo

    from sui_bot.monitoring.repository import Monitoring, Period

    snapshot = await Monitoring(issuance.database, ()).read(
        Period.ALL, now=NOW, timezone=ZoneInfo("UTC")
    )
    assert snapshot.money.payments == int(bool(charge))
    assert snapshot.executed.free == int(not charge)
    assert snapshot.executed.renew == int(kind == "renew")
    assert snapshot.executed.change == int(kind == "change")
    after = issuance.panel.cards[0]
    # A user-confirmed zero-cost change does not lift an administrative disable.
    assert after["enable"] is bool(charge)
    assert after["name"] == "example-client"
    assert "note" in after["desc"]
    assert after["expiry"] == (
        max(STAMP, expiry) + 30 * DAY if kind == "renew" or plan.full else expiry
    )
    assert after["up"] == (0 if plan.full else 5)
    assert after["remark"] == "preserve"
    assert after["inbounds"] == [3]


async def test_owner_change_and_zero_counter_ambiguity_stop_before_charge(issuance):
    service, view, key, plan = await selection(issuance, "renew")
    original = issuance.panel.cards[0]
    for changes in (
        {"desc": "TGID=101 PLAN=example"},
        {"up": 0, "down": 0, "guarded_write": False},
        {"name": "other"},
    ):
        issuance.panel.cards = [original | changes]
        with pytest.raises(ApplicationUnavailable):
            await service.confirm(view, key, NOW)
    assert not issuance.panel.writes


@pytest.mark.parametrize("price", [10000, 13000])
async def test_active_change_at_expiry_keeps_money_and_never_resends(issuance, price):
    from datetime import UTC, datetime

    expiry = STAMP + 20 * DAY
    service, view, key, _ = await selection(issuance, "change", price=price, expiry=expiry)
    order = await service.confirm(view, key, NOW)
    if price > 10000:
        await fund(issuance, order)

    def clock():
        return datetime.fromtimestamp(expiry, UTC)

    for _ in range(2):
        await AccessWorker(issuance.database, issuance.panel, "primary", clock).scan()
    value = await FinancialOrders(issuance.database).get(order.id, order.customer_ref)
    assert value.expired_change
    exceptions = await statuses(issuance.database, clock())
    if price > 10000:
        assert exceptions[order.id].reason == "expired"
    else:
        assert not exceptions
    assert value.application is None
    assert value.held == bool(value.receipt) == (price > 10000)
    history = History(issuance.database, lambda actor: actor == 200)
    expected = Mode.PROBLEMS if value.held else Mode.CLOSED
    for mode in Mode:
        page = await history.page(200, staff=True, mode=mode)
        if mode in {Mode.ALL, expected}:
            assert [record.value for record in page.records] == [value]
        else:
            assert not page.records
    assert not (await history.page(200, staff=True, mode=expected, owner=101)).records
    assert not (await history.page(200, staff=True, mode=expected, number="absent")).records
    assert not (await history.page(101, staff=False)).records
    assert not issuance.panel.writes


@pytest.mark.parametrize("kind,hidden", [("renew", False), ("renew", True), ("change", False)])
async def test_selected_card_to_order_with_replay_and_back(tmp_path, kind, hidden):
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from uuid import UUID

    from sui_bot.prototype.checkout import checkout_services
    from sui_bot.prototype.composition import compose
    from sui_bot.telegram.subscriptions.commerce import OPTIONS, VERIFY
    from tests.support.telegram_app import create_harness
    from tests.test_customer_checkout import Creator
    from tests.test_payment_evidence import MERCHANT
    from tests.trial_fixtures import Panel

    panel = Panel()
    panel.cards = [
        detail(
            name="sub_1234" + "c" * 24 + "9876",
            desc="TGID=1 PLAN=example",
            expiry=int(datetime.now(UTC).timestamp()) + DAY,
            nextReset=int(datetime.now(UTC).timestamp()) + DAY,
            volume=1000,
            remark="",
            inbounds=[],
        )
    ]
    app = await create_harness(tmp_path, panel=panel)
    try:
        for key in ("example", "second"):
            await offer(app.database, key)
        if hidden:
            async with app.database.transaction() as conn:
                await conn.execute("UPDATE catalog_offers SET state='hidden' WHERE key='example'")
        fake = Creator()
        fake.merchant_id = UUID(MERCHANT)
        payments = SimpleNamespace(client=fake, worker=SimpleNamespace(wake=lambda _: None))
        services = checkout_services(app.database, panel, payments, app.settings, "example_bot")
        app.dispatcher = compose(
            app.bot, app.database, app.settings, panel=panel, checkout=services
        )
        await app.text("/subscriptions")
        await app.click(kind)
        assert (await app.view()).state.route == OPTIONS
        await app.click("select_0")
        assert (await app.view()).state.route == VERIFY
        assert "sub_1234…9876" in app.card_text()
        assert panel.cards[0]["name"] not in app.card_text()
        await app.click("back")
        await app.click("select_0")
        data = app.button_data("confirm")
        await app.click("confirm")
        await app.click("confirm", data=data)
        assert len(fake.calls) == (1 if kind == "renew" else 0)
        snapshot = (await services.payments.active(1)).order.snapshot
        assert snapshot.kind == kind
        assert snapshot.target.client_name == panel.cards[0]["name"]
        await app.click("back")
        assert (await app.view()).state.route == OPTIONS
        await app.click("back")
        assert (await app.view()).state.params["client_id"] == 10
    finally:
        await app.bot.session.close()


@pytest.mark.parametrize("price", [10000, 13000])
async def test_staff_retry_requires_payment_while_worker_honors_free_changes(issuance, price):
    service, view, key, _ = await selection(issuance, "change", price=price, acknowledged=True)
    order = await service.confirm(view, key, NOW)
    orders = FinancialOrders(issuance.database)
    initial = await orders.get(order.id, order.customer_ref)
    assert not retryable(initial)
    if order.snapshot.charge.amount_minor:
        await fund(issuance, order)
        paid = await orders.get(order.id, order.customer_ref)
        assert retryable(paid)

    await AccessWorker(issuance.database, issuance.panel, "primary", lambda: NOW).scan()
    completed = await orders.get(order.id, order.customer_ref)
    assert completed.application.phase == ApplicationPhase.APPLIED
    assert not retryable(completed)
    assert len(issuance.panel.writes) == 1
