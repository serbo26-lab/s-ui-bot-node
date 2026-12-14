"""Forward schema 30 upgrade retains requests, verified money and operator recovery history."""

from dataclasses import replace

import aiosqlite
import pytest

from sui_bot.payments.inbox.repository import CallbackInbox
from sui_bot.payments.recovery.service import PaymentRecovery
from sui_bot.payments.recovery.store import decode
from sui_bot.storage import migrations
from tests.callback_fixtures import receive
from tests.recovery_fixtures import ACTOR
from tests.test_catalog_drafts import NOW
from tests.test_invoice_expiry_upgrade import assert_preserved, versions
from tests.test_payment_evidence import OTHER, Reader
from tests.test_platega_client import settings as settings
from tests.test_platega_verification import observation
from tests.test_recovery_upgrade import schema29


async def schema30(tmp_path, monkeypatch):
    store, selected, paid = await schema29(tmp_path, monkeypatch)
    with monkeypatch.context() as prior:
        prior.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:30])
        await migrations.migrate(store.database)
    wire = {
        "id": OTHER,
        "mechantId": str(paid.reference.expected.merchant_id),
        "payload": paid.reference.expected.payload,
        "status": "CONFIRMED",
        "paymentDetails": {"amount": 90, "currency": "RUB"},
    }
    recovery = await PaymentRecovery(store.database, lambda actor: actor == ACTOR).recover(
        ACTOR,
        paid.reference.order_id,
        paid.reference.customer_ref,
        OTHER,
        Reader(observation(wire)),
        now=NOW,
    )
    return store, selected, paid, recovery


async def assert_old_history(store, selected, paid, recovery):
    await assert_preserved(store, selected, paid)
    async with (
        store.database.connect() as connection,
        connection.execute("SELECT * FROM payment_recovery_observations") as cursor,
    ):
        row = await cursor.fetchone()
    assert decode(row) == recovery.observation


async def test_schema30_upgrade_preserves_prior_checksums_attempts_money_and_recovery(
    tmp_path, monkeypatch, settings
):
    store, selected, paid, recovery = await schema30(tmp_path, monkeypatch)
    before = await versions(store.database)
    await migrations.migrate(store.database)
    after = await versions(store.database)
    assert after[:30] == before
    assert after[30][0] == 31
    await assert_old_history(store, selected, paid, recovery)
    inbox = CallbackInbox(store.database, settings.credentials())
    await receive(inbox)
    assert len(await inbox.pending()) == 1
    await assert_old_history(store, selected, paid, recovery)


async def test_interrupted_schema31_removes_partial_ddl_and_retries_with_all_money_intact(
    tmp_path, monkeypatch, settings
):
    store, selected, paid, recovery = await schema30(tmp_path, monkeypatch)
    before = await versions(store.database)
    latest = migrations.MIGRATIONS[30]
    failing = replace(latest, statements=latest.statements[:2] + ("SELECT missing_callback_probe",))
    with monkeypatch.context() as failed:
        failed.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:30] + (failing,))
        with pytest.raises(aiosqlite.OperationalError, match="missing_callback_probe"):
            await migrations.migrate(store.database)
    assert await versions(store.database) == before
    async with (
        store.database.connect() as connection,
        connection.execute("SELECT name FROM sqlite_master WHERE name LIKE 'platega_%'") as cursor,
    ):
        assert await cursor.fetchall() == []
    await assert_old_history(store, selected, paid, recovery)
    await migrations.migrate(store.database)
    inbox = CallbackInbox(store.database, settings.credentials())
    assert (await receive(inbox)).duplicate is False
    await assert_old_history(store, selected, paid, recovery)
