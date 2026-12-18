"""Private payment archives and staff-only closure through real Telegram updates."""

from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from aiogram.types import User

from sui_bot.content.repository import ContentRepository
from sui_bot.migration.exchange import HistoricalOrder, HistoricalPaymentEvent
from sui_bot.payments.issuance.models import InvoiceUnavailable
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram.accounts.history import (
    ABANDON,
    ARCHIVE,
    DIRECTORY,
    REGISTRY,
    STAFF_ARCHIVE,
    STAFF_ENTRY,
    amount_fields,
)
from sui_bot.telegram.copy import SqlCopy
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.telegram_app import NOW, create_harness
from tests.test_catalog_visibility_browser import setup as setup
from tests.test_customer_checkout import customer_checkout as customer_checkout
from tests.trial_fixtures import offer


async def test_staff_close_unissued_order_requires_confirmation_and_survives_back(
    customer_checkout, monkeypatch
):
    app, services, creation, _, _, _ = customer_checkout
    # The order is committed. No invoice or provider call has been made yet.
    monkeypatch.setattr(services.payments, "issue", AsyncMock(side_effect=InvoiceUnavailable()))
    await app.click("confirm")
    value = await services.payments.active(1)
    assert value.held
    assert value.creation is None
    await app.text("/admin")
    await app.click("payments")
    await app.click("order_0")
    message = app.session.card_id
    await app.click("abandon")
    assert (await app.view()).state.route == ABANDON
    assert value.order.id in app.card_text()
    assert "Закрыть заказ до выставления счёта?" in app.card_text()
    assert set((await app.view()).state.actions) == {"save"}
    await app.click("back")
    assert (await app.view()).state.route == STAFF_ENTRY
    assert (await services.payments.active(1)).held
    await app.click("abandon")
    save = app.button_data("save")
    await app.click("save")
    await app.click("save", data=save)
    assert (await app.view()).state.route == STAFF_ENTRY
    assert "Счёт закрыт" in app.card_text(focused=True)
    assert app.session.card_id == message
    assert await services.payments.active(1) is None
    assert not creation.calls


async def seed_archive(app):
    await offer(app.database, "example")
    created = NOW - timedelta(days=30)
    record = HistoricalOrder(
        id="archive-42",
        owner=1,
        kind="purchase",
        offer="example",
        period="period",
        terms=None,
        charge=None,
        created=created,
        provider="stars",
        status="applied",
        stars=25,
        applied_at=created + timedelta(minutes=10),
        proof_sha256="b" * 64,
        unresolved=False,
        events=tuple(
            HistoricalPaymentEvent(
                id=n, kind=f"stage_{n}", at=created + timedelta(minutes=n), role="system"
            )
            for n in range(1, 10)
        ),
    )
    async with app.database.transaction() as connection:
        await connection.execute(
            "INSERT INTO historical_orders VALUES(?,?,?,?,?,?,?)",
            (
                record.id,
                record.owner,
                to_timestamp(created),
                record.provider,
                None,
                record.model_dump_json(),
                0,
            ),
        )


@pytest.mark.parametrize("staff", [False, True])
async def test_payment_archive_limits_identity_and_events_to_authorized_views(tmp_path, staff):
    app = await create_harness(tmp_path, test_users=(2,))
    try:
        await app.text("/start")
        await seed_archive(app)
        copy = SqlCopy(ContentRepository(app.database))
        assert (await amount_fields(copy, 10025, None))["display_amount"] == "100,25 ₽"
        assert (await amount_fields(copy, None, None))["display_amount"] == "нет данных"
        await app.text("/admin" if staff else "/profile")
        await app.click("payments")
        message = app.session.card_id
        await app.click("order_0")
        view = await app.view()
        assert view.state.route == (STAFF_ARCHIVE if staff else ARCHIVE)
        assert "#archive-42" in app.card_text()
        assert "Сумма: 25 ⭐" in app.card_text()
        assert "₽" not in app.card_text()
        assert app.session.card_id == message
        if staff:
            assert set(view.state.actions) == {"next", "profile"}
            assert "stage_9" in app.card_text()
            await app.click("next")
            assert (await app.view()).state.params["page"] == 1
            assert "stage_1" in app.card_text()
            await app.click("profile")
            await app.click("back")
            assert (await app.view()).state.params["page"] == 1
            await app.click("previous")
            assert (await app.view()).state.params["page"] == 0
        else:
            assert not view.state.actions
            assert "stage_" not in app.card_text()
        await app.click("back")
        assert (await app.view()).state.route == (REGISTRY if staff else DIRECTORY)
        assert app.session.card_id == message
        stranger = User(id=2, is_bot=False, first_name="Other")
        await app.text("/profile", actor=stranger)
        await app.click("payments", actor=stranger)
        assert "Заказов пока нет" in app.card_text()
    finally:
        await app.bot.session.close()
