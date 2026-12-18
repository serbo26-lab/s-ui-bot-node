"""Schema34 preserves closures, money and negative history without implicit effects."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import aiosqlite
import pytest

from sui_bot.integrations.platega.verification import correlate_transaction
from sui_bot.orders.closure.service import LocalOrderClosure
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.payments.reconciliation import observations, queue
from sui_bot.payments.reconciliation.models import Code
from sui_bot.payments.reconciliation.repository import ReconciliationWork
from sui_bot.storage import migrations
from sui_bot.users.models import TelegramIdentity
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_catalog_drafts import NOW
from tests.test_invoice_expiry_upgrade import versions
from tests.test_orders import order_setup, reserve
from tests.test_payment_evidence import MERCHANT, OTHER, TRANSACTION, Reader, observation


async def predecessor(tmp_path, monkeypatch):
    with monkeypatch.context() as legacy:
        legacy.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:33])
        source = await order_setup(tmp_path / "schema33.sqlite")
    closed_order = await reserve(source)
    closure = await LocalOrderClosure(source.database).abandon(100, closed_order.id, now=NOW)
    paid_order = await reserve(source, customer=source.other)
    payments = PaymentEvidenceLedger(source.database)
    reference = await payments.register(paid_order.id, source.other, TRANSACTION, MERCHANT, now=NOW)
    receipt = await payments.verify(
        paid_order.id,
        source.other,
        Reader(observation(SimpleNamespace(reference=reference))),
        now=NOW,
    )
    third = await source.customers.observe(
        TelegramIdentity(telegram_id=300, username=None, first_name="Historical"), NOW
    )
    unpaid = await reserve(source, customer=third.reference)
    unpaid_ref = await payments.register(unpaid.id, third.reference, OTHER, MERCHANT, now=NOW)
    claim = await ReconciliationWork(source.database, MERCHANT).claim(now=NOW, transaction_id=OTHER)
    evidence = correlate_transaction(
        unpaid_ref.expected, observation(SimpleNamespace(reference=unpaid_ref), status="CANCELED")
    )
    async with source.database.transaction() as connection:
        # Original pre-closure provider history does not invoke the newer closure hook.
        await observations.record(
            connection, claim, Code.MATCHED, NOW, order_id=unpaid.id, evidence=evidence
        )
        await queue.finish(connection, claim, Code.MATCHED, NOW, delay=timedelta(hours=1))
    return source, closed_order, closure, paid_order, receipt, unpaid


async def rows(database, table):
    async with (
        database.connect() as connection,
        connection.execute("SELECT * FROM " + table) as cursor,
    ):
        return [tuple(row) for row in await cursor.fetchall()]


@pytest.mark.parametrize("interrupted", [False, True])
async def test_forward34_preserves_proofs_and_money_without_implicit_closure_or_apply(
    tmp_path, monkeypatch, interrupted
):
    source, closed_order, closure, paid_order, receipt, unpaid = await predecessor(
        tmp_path, monkeypatch
    )
    prior = await versions(source.database)
    tables = (
        "commercial_orders",
        "commercial_order_holds",
        "payment_references",
        "payment_receipts",
        "platega_reconciliation_signals",
        "platega_reconciliation_reads",
    )
    before = {name: await rows(source.database, name) for name in tables}
    old_closures = await rows(source.database, "commercial_order_closures")
    if interrupted:
        current = migrations.MIGRATIONS[:34]
        point = current[-1].statements.index("DROP TABLE commercial_order_closures") + 1
        broken = replace(
            current[-1], statements=(*current[-1].statements[:point], "SELECT absent_column")
        )
        with monkeypatch.context() as broken_version:
            broken_version.setattr(migrations, "MIGRATIONS", (*current[:-1], broken))
            with pytest.raises(aiosqlite.OperationalError):
                await migrations.migrate(source.database)
        assert await versions(source.database) == prior
        assert await rows(source.database, "commercial_order_closures") == old_closures
        async with (
            source.database.connect() as connection,
            connection.execute(
                "SELECT name FROM sqlite_master WHERE name='closed_order_no_create_claim'"
            ) as cursor,
        ):
            assert await cursor.fetchone() is not None
    await migrations.migrate(source.database)
    after = await versions(source.database)
    assert after[:33] == prior
    assert after[33][0] == 34
    assert {name: await rows(source.database, name) for name in tables} == before
    local = await FinancialOrders(source.database).get(closed_order.id, source.customer)
    assert local.closure == closure
    assert local.obligation is None
    paid = await FinancialOrders(source.database).get(paid_order.id, source.other)
    assert paid.receipt == receipt
    assert paid.obligation.operation_id == paid_order.id
    assert paid.obligation.created_at == receipt.verified_at
    pending = await FinancialOrders(source.database).get(unpaid.id, unpaid.customer_ref)
    assert pending.closure is None
    assert pending.obligation is None
    assert pending.held
    assert len(await rows(source.database, "paid_order_obligations")) == 1
    await migrations.migrate(source.database)
    assert len(await rows(source.database, "paid_order_obligations")) == 1
