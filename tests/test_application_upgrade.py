"""An interrupted direct upgrade preserves money and does not enqueue guessed grants."""

from dataclasses import replace
from types import SimpleNamespace

import aiosqlite
import pytest

from sui_bot.payments.repository import PaymentEvidenceLedger
from sui_bot.storage import migrations
from tests.test_invoice_expiry_upgrade import versions
from tests.test_orders import NOW, order_setup, reserve
from tests.test_payment_evidence import MERCHANT, TRANSACTION, Reader, observation


async def rows(database, table):
    assert table in {
        "commercial_orders",
        "commercial_order_holds",
        "payment_references",
        "payment_receipts",
        "paid_order_obligations",
        "paid_application_work",
        "paid_application_intents",
        "paid_application_attempts",
    }
    async with (
        database.connect() as connection,
        connection.execute("SELECT * FROM " + table) as cursor,
    ):
        return [tuple(row) for row in await cursor.fetchall()]


@pytest.mark.parametrize("interrupted", [False, True])
async def test_schema34_upgrade_is_atomic_and_does_not_prepare_historical_paid_orders(
    tmp_path, monkeypatch, interrupted
):
    current = migrations.MIGRATIONS
    with monkeypatch.context() as changes:
        changes.setattr(migrations, "MIGRATIONS", current[:34])
        source = await order_setup(tmp_path / "schema34.sqlite")
    selected = await reserve(source)
    ledger = PaymentEvidenceLedger(source.database)
    reference = await ledger.register(selected.id, source.customer, TRANSACTION, MERCHANT, now=NOW)
    receipt = await ledger.verify(
        selected.id,
        source.customer,
        Reader(observation(SimpleNamespace(reference=reference))),
        now=NOW,
    )
    original = await versions(source.database)
    tables = (
        "commercial_orders",
        "commercial_order_holds",
        "payment_references",
        "payment_receipts",
        "paid_order_obligations",
    )
    before = {name: await rows(source.database, name) for name in tables}
    if interrupted:
        failed = replace(current[-1], statements=(*current[-1].statements, "SELECT absent_column"))
        with monkeypatch.context() as changes:
            changes.setattr(migrations, "MIGRATIONS", (*current[:-1], failed))
            with pytest.raises(aiosqlite.OperationalError):
                await migrations.migrate(source.database)
        assert await versions(source.database) == original
        async with (
            source.database.connect() as connection,
            connection.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE 'paid_application_%'"
            ) as cursor,
        ):
            assert await cursor.fetchall() == []
    await migrations.migrate(source.database)
    assert (await versions(source.database))[:34] == original
    assert {name: await rows(source.database, name) for name in tables} == before
    assert await ledger.receipt(selected.id, source.customer) == receipt
    for table in ("paid_application_work", "paid_application_intents", "paid_application_attempts"):
        assert await rows(source.database, table) == []
