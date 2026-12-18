"""Append-only schema33 preserves schema32 orders, holds and verified money."""

from dataclasses import replace
from types import SimpleNamespace

import aiosqlite
import pytest

from sui_bot.orders.closure.service import LocalOrderClosure
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.storage import migrations
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_catalog_drafts import NOW
from tests.test_invoice_expiry_upgrade import versions
from tests.test_orders import order_setup, reserve
from tests.test_payment_evidence import MERCHANT, TRANSACTION, Reader, observation


async def predecessor(tmp_path, monkeypatch):
    current = migrations.MIGRATIONS
    with monkeypatch.context() as changes:
        changes.setattr(migrations, "MIGRATIONS", current[:32])
        source = await order_setup(tmp_path / "schema32.sqlite")
    unrequested = await reserve(source)
    known = await reserve(source, customer=source.other)
    payments = PaymentEvidenceLedger(source.database)
    reference = await payments.register(known.id, source.other, TRANSACTION, MERCHANT, now=NOW)
    receipt = await payments.verify(
        known.id, source.other, Reader(observation(SimpleNamespace(reference=reference))), now=NOW
    )
    return source, unrequested, known, reference, receipt


async def rows(database, table):
    async with (
        database.connect() as connection,
        connection.execute("SELECT * FROM " + table) as cursor,
    ):
        return [tuple(row) for row in await cursor.fetchall()]


@pytest.mark.parametrize("interrupted", [False, True])
async def test_upgrade_preserves_orders_holds_and_reference_then_supports_local_closure(
    tmp_path, monkeypatch, interrupted
):
    source, unrequested, known, reference, receipt = await predecessor(tmp_path, monkeypatch)
    original = await versions(source.database)
    tables = (
        "commercial_orders",
        "commercial_order_holds",
        "payment_references",
        "payment_receipts",
        "platega_reconciliation_signals",
    )
    before = {name: await rows(source.database, name) for name in tables}
    if interrupted:
        current = migrations.MIGRATIONS
        failing = replace(current[-1], statements=(*current[-1].statements, "SELECT absent_column"))
        with monkeypatch.context() as changes:
            changes.setattr(migrations, "MIGRATIONS", (*current[:-1], failing))
            with pytest.raises(aiosqlite.OperationalError):
                await migrations.migrate(source.database)
        assert await versions(source.database) == original
        async with (
            source.database.connect() as connection,
            connection.execute(
                "SELECT name FROM sqlite_master WHERE name='commercial_order_closures'"
            ) as cursor,
        ):
            assert await cursor.fetchone() is None
    await migrations.migrate(source.database)
    after = await versions(source.database)
    assert after[:32] == original
    assert after[32][0] == 33
    assert {name: await rows(source.database, name) for name in tables} == before
    assert (
        await PaymentEvidenceLedger(source.database).reference(known.id, source.other) == reference
    )
    assert (
        await FinancialOrders(source.database).get(unrequested.id, source.customer)
    ).closure is None
    await LocalOrderClosure(source.database).abandon(100, unrequested.id, now=NOW)
    assert await source.ledger.active(source.customer) is None
    assert await source.ledger.active(source.other) == known
    assert await PaymentEvidenceLedger(source.database).receipt(known.id, source.other) == receipt
