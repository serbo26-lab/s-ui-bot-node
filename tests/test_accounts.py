"""Private entry, exact Back and shared profile tests using the composed dispatcher."""

from unittest.mock import AsyncMock

import pytest
from aiogram.types import User

from sui_bot.orders.models import OrderUnavailable
from sui_bot.payments.reading.history import History
from sui_bot.prototype.composition import compose
from sui_bot.referrals.service import Mode, policy, summary
from sui_bot.telegram.accounts.history import CONFIRM, ENTRY, REGISTRY, STAFF_ENTRY
from sui_bot.telegram.accounts.modes import MODES
from sui_bot.telegram.accounts.profile import ACCOUNT, INVITES, invitees
from sui_bot.telegram.admin.home import HOME
from sui_bot.telegram.profiles.views import PROFILE
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.telegram_app import create_harness
from tests.test_catalog_visibility_browser import setup as setup
from tests.test_customer_checkout import customer_checkout as customer_checkout


async def test_real_private_start_binds_after_registration_and_profile_survives_restart(
    tmp_path, monkeypatch
):
    reads = AsyncMock(wraps=invitees)
    monkeypatch.setattr("sui_bot.telegram.accounts.profile.invitees", reads)
    app = await create_harness(tmp_path, test_users=(2,))
    actor = User(id=2, is_bot=False, first_name="Example", username="person")
    try:
        await app.text("/start")
        await app.text("/start", actor=actor)
        for link in ("ref_2", "ref_1", "ref_1"):
            await app.text("/start " + link, actor=actor)
        async with app.database.connect() as conn:
            assert (await summary(conn, 1)).invited == 1
        await app.text("/profile")
        assert (await app.view()).state.route == ACCOUNT
        assert "В сервисе с" in app.card_text()
        reads.assert_not_awaited()
        await app.click("invites")
        reads.assert_awaited_once()
        assert (await app.view()).state.route == INVITES
        assert "@person" in app.card_text()
        app.dispatcher = compose(app.bot, app.database, app.settings)
        await app.click("back")
        assert (await app.view()).state.route == ACCOUNT
        await app.click("payments")
        assert "Заказов пока нет" in app.card_text()
        await app.click("back")
        await app.click("close")
    finally:
        await app.bot.session.close()


async def test_invite_without_username_never_discloses_the_invitee_id(tmp_path):
    actor = User(id=987654321, is_bot=False, first_name="Example")
    app = await create_harness(tmp_path, test_users=(actor.id,))
    try:
        await app.text("/start")
        await app.text("/start ref_1", actor=actor)
        await app.text("/profile")
        await app.click("invites")
        assert "Участник 1 — присоединился" in app.card_text()
        assert str(actor.id) not in app.card_text()
    finally:
        await app.bot.session.close()


async def test_sales_requires_confirmed_current_mode(tmp_path):
    app = await create_harness(tmp_path)
    try:
        await app.text("/admin")
        await app.click("sales")
        await app.click("referrals")
        assert (await app.view()).state.route == MODES
        await app.click("paused")
        async with app.database.connect() as conn:
            assert (await policy(conn)).mode == Mode.ENABLED
        data = app.button_data("save")
        await app.click("save")
        await app.click("save", data=data)
        async with app.database.connect() as conn:
            current = await policy(conn)
            assert current.mode == Mode.PAUSED
            assert current.revision == 2
        await app.click("earned")
        await app.click("back")
        await app.click("back")
        assert (await app.view()).state.route == "admin.sales"
    finally:
        await app.bot.session.close()


async def test_both_histories_manual_authorization_and_profile_back(customer_checkout):
    app, services, creation, wakes, panel, _ = customer_checkout
    await app.click("confirm")
    order = (await services.payments.active(1)).order
    history = History(app.database, app.settings.is_administrator)
    for staff in (False, True):
        with pytest.raises(OrderUnavailable):
            await history.selected(2, order.id, staff=staff)
    await app.text("/profile")
    await app.click("payments")
    await app.click("order_0")
    assert (await app.view()).state.route == ENTRY
    assert "manual" not in (await app.view()).state.actions
    assert order.id in app.card_text()
    before = len(wakes)
    await app.click("refresh")
    assert len(wakes) == before
    await app.click("check")
    assert len(wakes) > before
    await app.click("back")
    await app.text("/admin")
    await app.click("payments")
    assert (await app.view()).state.route == REGISTRY
    await app.click("order_0")
    await app.click("profile")
    assert (await app.view()).state.route == PROFILE
    assert "\n\n\n" not in app.card_text()
    await app.click("back")
    assert (await app.view()).state.route == STAFF_ENTRY
    await app.click("manual")
    assert (await app.view()).state.route == CONFIRM
    assert (await services.payments.active(1)).manual_at is None
    await app.click("save")
    authorized = await services.payments.active(1)
    assert authorized.manual_actor == 1
    assert authorized.receipt is None
    assert authorized.application is None
    assert (await app.view()).state.route == STAFF_ENTRY
    assert "retry" not in (await app.view()).state.actions
    assert len(creation.calls) == 1
    await app.click("back")
    await app.click("back")
    assert (await app.view()).state.route == HOME


async def test_window_review_cancel_and_apply(tmp_path):
    from sui_bot.orders.access.review import window

    app = await create_harness(tmp_path)
    try:
        await app.text("/admin")
        await app.click("sales")
        await app.click("window")
        await app.click("plus_1")
        await app.click("back")
        async with app.database.connect() as conn:
            assert await window(conn) == (1, 30)
        await app.click("window")
        for _ in range(3):
            await app.click("minus_10")
        await app.click("save")
        async with app.database.connect() as conn:
            assert await window(conn) == (2, 0)
    finally:
        await app.bot.session.close()


async def test_payment_directory_filters_search_details_and_scope(customer_checkout):
    app, services, *_ = customer_checkout
    await app.click("confirm")
    order = (await services.payments.active(1)).order
    await app.text("/admin")
    await app.click("payments")
    await app.click("filter_closed")
    assert "order_0" not in (await app.view()).state.actions
    await app.click("filter_awaiting")
    await app.click("search")
    await app.text("invalid")
    await app.text("№" + order.id)
    assert (await app.view()).state.params["order_id"] == order.id
    await app.click("order_0")
    for action in ("details", "events"):
        await app.click(action)
        assert (await app.view()).state.route == (
            "admin.payment_events" if action == "events" else "admin.payment_info"
        )
        await app.click("back")
    await app.click("profile")
    await app.click("payments")
    assert (await app.view()).state.params["owner"] == 1
    await app.click("back")
    assert (await app.view()).state.route == PROFILE
    await app.click("back")
    await app.click("back")
    await app.click("back")
    assert (await app.view()).state.params["mode"] == "awaiting"
    await app.click("search")
    await app.text("2")
    assert "order_0" not in (await app.view()).state.actions


async def test_recover_known_transaction_after_unknown_invoice_without_resend(customer_checkout):
    from dataclasses import replace
    from types import SimpleNamespace

    from tests.recovery_fixtures import observation
    from tests.test_payment_evidence import TRANSACTION, Reader

    app, services, creator, _, panel, _ = customer_checkout
    creator.failure = True
    await app.click("confirm")
    current = await services.payments.active(1)
    reader = Reader(observation(SimpleNamespace(prepared=current.creation)))
    app.dispatcher = compose(
        app.bot, app.database, app.settings, panel=panel, checkout=replace(services, reader=reader)
    )
    await app.text("/admin")
    await app.click("payments")
    await app.click("order_0")
    await app.click("recover")
    await app.text("invalid")
    await app.text(TRANSACTION)
    assert (await app.view()).state.route == STAFF_ENTRY
    assert (await services.payments.active(1)).receipt
    assert len(creator.calls) == len(reader.calls) == 1


async def test_invites_paginate_late_registrations_without_losing_the_profile(tmp_path):
    app = await create_harness(tmp_path, test_users=tuple(range(2, 14)))
    try:
        await app.text("/start")
        for i in range(2, 14):
            await app.text(
                "/start ref_1",
                actor=User(id=i, is_bot=False, first_name="Guest", username="person" + str(i)),
            )
        await app.text("/profile")
        await app.click("invites")
        assert app.card_text().count("@person") == 10
        await app.click("next")
        assert app.card_text().count("@person") == 2
        await app.click("back")
        assert (await app.view()).state.route == ACCOUNT
    finally:
        await app.bot.session.close()


async def test_invite_address_matches_its_copy_button_and_only_it_is_inline_code(tmp_path):
    from sui_bot.content.repository import ContentRepository
    from sui_bot.telegram.accounts.profile import profile
    from sui_bot.telegram.copy import SqlCopy

    app = await create_harness(tmp_path)
    try:
        await app.text("/start")
        screen = await profile(
            SqlCopy(ContentRepository(app.database)), 1, "ExampleBot", detail=True
        )
        (address,) = [b.copy_text for row in screen.buttons for b in row if b.copy_text]
        (span,) = [e for e in screen.body.entities if e.type == "code"]
        encoded = screen.body.text.encode("utf-16-le")
        value = encoded[2 * span.offset : 2 * (span.offset + span.length)].decode("utf-16-le")
        assert value == address
        assert value.endswith("/ExampleBot?start=ref_1")
    finally:
        await app.bot.session.close()
