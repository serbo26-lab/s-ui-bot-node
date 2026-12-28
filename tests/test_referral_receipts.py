"""Receipt ordering, paused accrual and upgrade from the manual-credit schema."""

import sqlite3
from contextlib import closing
from unittest.mock import AsyncMock

import pytest

from sui_bot.local_access import Selection
from sui_bot.orders.application.manual import ManualFulfillment
from sui_bot.orders.application.worker import PaidPurchaseWorker
from sui_bot.referrals.service import Mode, Referrals, summary
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_catalog_publication import catalog as catalog
from tests.test_commercial_runtime import register
from tests.test_native_paid_application import fund, order_for, service_for
from tests.test_payment_evidence import MERCHANT, TRANSACTION
from tests.test_purchase_checkout import checkout as checkout


@pytest.fixture
def schema68(monkeypatch):
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:68])
        # Reproduce issuance before templates existed, only while building the v68 fixture.
        old.setattr("sui_bot.remarks.desired", AsyncMock(return_value=None))
        old.setattr("sui_bot.local_access.resolve", AsyncMock(return_value=None))
        old.setattr("sui_bot.warp_access.read", AsyncMock(return_value=Selection(0, {})))
        yield old


async def manually_delivered(checkout):
    db, now = checkout.database, checkout.clock.now
    await register(checkout, 200)
    assert await Referrals(db).accept(100, "ref_200", now)
    panel, application = service_for(checkout)
    order = await order_for(checkout)
    await PaymentEvidenceLedger(db).register(
        order.id, order.customer_ref, TRANSACTION, MERCHANT, now=now
    )
    await ManualFulfillment(db, lambda actor: actor == 200, "panel-one").authorize(
        200, order, now=now
    )
    await PaidPurchaseWorker(application).apply_pending()
    assert len(panel.writes) == 1
    return order


async def contributions(db):
    async with (
        db.connect() as conn,
        conn.execute("SELECT * FROM referral_contributions") as rows,
    ):
        return [tuple(row) for row in await rows.fetchall()]


async def test_manual_history_survives_upgrade_restore_and_late_receipt(
    schema68, checkout, tmp_path
):
    db = checkout.database
    order = await manually_delivered(checkout)
    original = await contributions(db)
    assert len(original) == 1
    restored = Database(tmp_path / "restored.sqlite")
    async with db.connect() as conn, restored.connect() as copy:
        await conn.backup(copy)
    schema68.undo()
    for current in (db, restored):
        await migrations.migrate(current)
        await migrations.migrate(current)
        assert await contributions(current) == original
        with closing(sqlite3.connect(current.path)) as conn:
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    await fund(checkout, order)
    assert await contributions(db) == original


@pytest.mark.parametrize("mode", [Mode.PAUSED, Mode.EARNED, Mode.ENABLED])
async def test_late_payment_checks_current_policy_once(checkout, mode):
    db, now = checkout.database, checkout.clock.now
    order = await manually_delivered(checkout)
    assert not await contributions(db)
    if mode != Mode.ENABLED:
        await Referrals(db).switch(200, 1, mode, now)
    await fund(checkout, order)
    if mode != Mode.ENABLED:
        await Referrals(db).switch(200, 2, Mode.ENABLED, now)
    await fund(checkout, order)
    async with Database(db.path).connect() as conn:
        assert (await summary(conn, 200)).qualified == int(mode == Mode.ENABLED)
