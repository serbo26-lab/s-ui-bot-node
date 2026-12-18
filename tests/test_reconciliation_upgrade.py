"""Schema 31 queue expansion retains callbacks, counters, money and operator history."""

from dataclasses import replace

import aiosqlite
import pytest

from sui_bot.integrations.platega.callbacks import decode_callback
from sui_bot.payments.inbox.codec import encode
from sui_bot.payments.reconciliation.repository import ReconciliationWork
from sui_bot.storage import migrations
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.users.models import TelegramIdentity
from tests.callback_fixtures import encoded_callback
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_callback_inbox_upgrade import assert_old_history, schema30
from tests.test_catalog_drafts import NOW
from tests.test_invoice_expiry_upgrade import versions
from tests.test_orders import reserve
from tests.test_payment_evidence import MERCHANT, OTHER, TRANSACTION
from tests.test_platega_client import SECRET
from tests.test_platega_client import settings as settings

THIRD = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee4"


async def legacy31(tmp_path, monkeypatch, settings):
    store, selected, paid, recovery = await schema30(tmp_path, monkeypatch)
    with monkeypatch.context() as prior:
        prior.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:31])
        await migrations.migrate(store.database)
    customer = await store.customers.observe(
        TelegramIdentity(telegram_id=600, username=None, first_name="Example"), NOW
    )
    order = await reserve(store, customer=customer.reference, request="f" * 32)
    extra = await PaymentEvidenceLedger(store.database).register(
        order.id, customer.reference, THIRD, MERCHANT, now=NOW
    )
    async with store.database.transaction() as connection:
        for event_id, (transaction, requested, completed) in enumerate(
            ((TRANSACTION, 3, 1), (OTHER, 2, 2)), 1
        ):
            notice = decode_callback(
                settings.credentials(), MERCHANT, SECRET, encoded_callback(id=transaction)
            )
            data, fingerprint = encode(notice)
            await connection.execute(
                "INSERT INTO platega_callback_events(id,merchant_id,subject_id,kind,event_json,"
                "event_hash,received_at) VALUES(?,?,?,'transaction',?,?,?)",
                (event_id, MERCHANT, transaction, data, fingerprint, to_timestamp(NOW)),
            )
            # The predecessor application wrote exactly these schema-31 fields.
            await connection.execute(
                "INSERT INTO platega_reconciliation_signals(merchant_id,transaction_id,"
                "requested_generation,completed_generation,requested_at,latest_event_id) "
                "VALUES(?,?,?,?,?,?)",
                (MERCHANT, transaction, requested, completed, to_timestamp(NOW), event_id),
            )
    return store, selected, paid, recovery, extra


async def event_rows(database):
    async with (
        database.connect() as connection,
        connection.execute("SELECT * FROM platega_callback_events ORDER BY id") as cursor,
    ):
        return [tuple(row) for row in await cursor.fetchall()]


async def test_forward32_preserves_old_signals_and_enrolls_reference_without_callback(
    tmp_path, monkeypatch, settings
):
    store, selected, paid, recovery, extra = await legacy31(tmp_path, monkeypatch, settings)
    before_versions, before_events = (
        await versions(store.database),
        await event_rows(store.database),
    )
    await migrations.migrate(store.database)
    assert (await versions(store.database))[:31] == before_versions
    assert (await versions(store.database))[31][0] == 32
    assert await event_rows(store.database) == before_events
    await assert_old_history(store, selected, paid, recovery)
    work = ReconciliationWork(store.database, MERCHANT)
    first, second, third = await work.get(TRANSACTION), await work.get(OTHER), await work.get(THIRD)
    assert (first.requested_generation, first.completed_generation, first.latest_event_id) == (
        3,
        1,
        1,
    )
    assert (second.requested_generation, second.completed_generation, second.latest_event_id) == (
        2,
        2,
        2,
    )
    assert third.latest_event_id is None
    assert third.next_attempt_at == NOW
    assert (
        await PaymentEvidenceLedger(store.database).reference(extra.order_id, extra.customer_ref)
        == extra
    )
    assert await work.claim(now=NOW, transaction_id=THIRD) is not None
    async with (
        store.database.connect() as connection,
        connection.execute("PRAGMA foreign_key_check") as cursor,
    ):
        assert await cursor.fetchall() == []


async def test_interruption_after_old_queue_drop_restores_its_original_rows_and_guards(
    tmp_path, monkeypatch, settings
):
    store, selected, paid, recovery, extra = await legacy31(tmp_path, monkeypatch, settings)
    before_versions, before_events = (
        await versions(store.database),
        await event_rows(store.database),
    )
    latest = migrations.MIGRATIONS[31]
    cut = latest.statements.index("DROP TABLE platega_reconciliation_signals") + 1
    failed = replace(
        latest,
        statements=latest.statements[:cut]
        + ("SELECT missing_queue_probe",)
        + latest.statements[cut:],
    )
    with monkeypatch.context() as interrupted:
        interrupted.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:31] + (failed,))
        with pytest.raises(aiosqlite.OperationalError, match="missing_queue_probe"):
            await migrations.migrate(store.database)
    assert await versions(store.database) == before_versions
    assert await event_rows(store.database) == before_events
    await assert_old_history(store, selected, paid, recovery)
    async with store.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute("DELETE FROM platega_reconciliation_signals")
        async with connection.execute(
            "PRAGMA table_info(platega_reconciliation_signals)"
        ) as cursor:
            assert "lease_token" not in {row["name"] for row in await cursor.fetchall()}
    await migrations.migrate(store.database)
    assert (await ReconciliationWork(store.database, MERCHANT).get(THIRD)).latest_event_id is None
    await assert_old_history(store, selected, paid, recovery)
