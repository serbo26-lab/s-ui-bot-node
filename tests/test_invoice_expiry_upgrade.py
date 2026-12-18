"""A forward migration retains every attempted request and rolls back interrupted DDL."""

from dataclasses import replace

import aiosqlite
import pytest

from sui_bot.integrations.platega.models import Transaction
from sui_bot.payments.issuance.models import Uncertainty
from sui_bot.payments.issuance.repository import InvoiceIntents
from sui_bot.storage import migrations
from sui_bot.users.models import TelegramIdentity
from tests.invoice_fixtures import PARAMETERS, result
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_catalog_drafts import NOW
from tests.test_orders import order_setup, reserve
from tests.test_payment_evidence import OTHER, TRANSACTION, Reader


async def predecessor(tmp_path, monkeypatch):
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:28])
        store = await order_setup(tmp_path / "predecessor.sqlite")
    intents = InvoiceIntents(store.database)
    payments = PaymentEvidenceLedger(store.database)
    selected = []
    paid = None
    for index, state in enumerate(("prepared", "requested", "unknown", "issued", "paid"), 1):
        identity = TelegramIdentity(telegram_id=index * 100, username=None, first_name="Example")
        customer = await store.customers.observe(identity, NOW)
        order = await reserve(store, customer=customer.reference, request=chr(96 + index) * 32)
        await intents.prepare(order.id, customer.reference, PARAMETERS, now=NOW)
        if state != "prepared":
            await intents.claim(order.id, customer.reference, now=NOW)
        if state == "unknown":
            await intents.unknown(order.id, customer.reference, Uncertainty.PROVIDER)
        elif state in {"issued", "paid"}:
            transaction_id = TRANSACTION if state == "issued" else OTHER
            await intents.complete(
                order.id, customer.reference, result(transaction_id=transaction_id), now=NOW
            )
        if state == "paid":
            reference = await payments.reference(order.id, customer.reference)
            observed = Transaction(
                id=reference.expected.transaction_id,
                merchant_id=reference.expected.merchant_id,
                payload=reference.expected.payload,
                status="CONFIRMED",
                currency="RUB",
                amount="90",
            )
            paid = await payments.verify(order.id, customer.reference, Reader(observed), now=NOW)
        selected.append(await intents.get(order.id, customer.reference))
    assert paid is not None
    return store, selected, paid


async def versions(database):
    async with (
        database.connect() as connection,
        connection.execute(
            "SELECT version,checksum FROM schema_migrations ORDER BY version"
        ) as cursor,
    ):
        return [tuple(row) for row in await cursor.fetchall()]


async def assert_preserved(store, selected, paid):
    intents = InvoiceIntents(store.database)
    payments = PaymentEvidenceLedger(store.database)
    for original in selected:
        assert await intents.get(original.order_id, original.customer_ref) == original
    assert await payments.receipt(paid.reference.order_id, paid.reference.customer_ref) == paid
    async with store.database.connect() as connection:
        async with connection.execute("PRAGMA integrity_check") as cursor:
            assert (await cursor.fetchone())[0] == "ok"
        async with connection.execute("PRAGMA foreign_key_check") as cursor:
            assert await cursor.fetchall() == []


async def test_schema_28_upgrade_preserves_all_phases_original_bytes_and_paid_money(
    tmp_path, monkeypatch
):
    store, selected, paid = await predecessor(tmp_path, monkeypatch)
    original_versions = await versions(store.database)
    await migrations.migrate(store.database)
    updated_versions = await versions(store.database)
    assert updated_versions[:28] == original_versions
    assert updated_versions[28][0] == 29
    await assert_preserved(store, selected, paid)
    first = selected[0]
    intents = InvoiceIntents(store.database)
    await intents.claim(first.order_id, first.customer_ref, now=NOW)
    unknown_expiry = result(
        transaction_id="aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee4", expires_in_seconds=None
    )
    issued = await intents.complete(first.order_id, first.customer_ref, unknown_expiry, now=NOW)
    assert issued.invoice.expires_in_seconds is None
    assert issued.content == first.content


async def test_interrupted_rebuild_restores_original_table_triggers_and_money(
    tmp_path, monkeypatch
):
    store, selected, paid = await predecessor(tmp_path, monkeypatch)
    original_versions = await versions(store.database)
    latest = migrations.MIGRATIONS[28]
    cut = latest.statements.index("DROP TABLE invoice_creation_intents") + 1
    statements = (
        latest.statements[:cut] + ("SELECT missing_migration_probe",) + latest.statements[cut:]
    )
    failing = replace(latest, statements=statements)
    with monkeypatch.context() as interrupted:
        interrupted.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:28] + (failing,))
        with pytest.raises(aiosqlite.OperationalError, match="missing_migration_probe"):
            await migrations.migrate(store.database)
    assert await versions(store.database) == original_versions
    await assert_preserved(store, selected, paid)
    async with store.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute("DELETE FROM invoice_creation_intents")
        async with connection.execute(
            "SELECT name FROM sqlite_master WHERE name='invoice_creation_intents_expiry'"
        ) as cursor:
            assert await cursor.fetchone() is None
    await migrations.migrate(store.database)
    await assert_preserved(store, selected, paid)
