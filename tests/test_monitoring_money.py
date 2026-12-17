"""Monitoring reads verified money without counting invoice creation as payment or access."""

from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from sui_bot.monitoring.models import MonitoringUnavailable, Period
from sui_bot.monitoring.repository import Monitoring
from sui_bot.monitoring.schema import SCHEMA
from tests.test_orders import orders as orders
from tests.test_payment_evidence import NOW, Reader, observation, verify
from tests.test_payment_evidence import journal as journal


async def setup(journal):
    database = journal.orders.database
    async with database.transaction() as connection:
        for statement in SCHEMA:
            await connection.execute(statement)
    return database


async def read(database, *, period=Period.TODAY, administrators=(999,), now=NOW):
    return await Monitoring(database, administrators).read(
        period, now=now, timezone=ZoneInfo("Europe/Moscow")
    )


async def test_bound_invoice_is_not_money_until_existing_verifier_records_it(journal):
    database = await setup(journal)
    assert (await read(database)).money.payments == 0
    receipt = await verify(journal)
    current = await read(database)
    assert current.money.payments == 1
    assert current.money.order_minor == journal.order.snapshot.charge.amount_minor
    assert await journal.ledger.receipt(journal.order.id, journal.orders.customer) == receipt
    async with (
        database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM commercial_order_holds") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 1


async def test_customer_fee_and_rounding_are_not_mislabeled_as_order_revenue(journal):
    database = await setup(journal)
    reader = Reader(
        observation(
            journal,
            amount=Decimal("102"),
            commission=Decimal("11.25"),
            commission_type=0,
            payment_method="SBPQR",
            paid_amount=Decimal("102"),
            pending_amount=Decimal(0),
        )
    )
    receipt = await verify(journal, reader=reader)
    assert receipt.evidence.received_amount_minor == 10200
    assert receipt.evidence.customer_fee_minor == 1125 and receipt.evidence.rounding_minor == 75
    assert (await read(database)).money.order_minor == 9000


async def test_admin_exclusion_applies_only_to_summary_not_the_financial_source(journal):
    database = await setup(journal)
    receipt = await verify(journal)
    assert (await read(database, administrators=(100,))).money.payments == 0
    assert (await read(database)).money.payments == 1
    assert await journal.ledger.receipt(journal.order.id, journal.orders.customer) == receipt


async def test_period_uses_receipt_confirmation_time_instead_of_order_creation_time(journal):
    database = await setup(journal)
    later = NOW + timedelta(days=2)
    await verify(journal, now=later)
    assert (await read(database, now=NOW)).money.payments == 0
    assert (await read(database, now=later)).money.payments == 1
    assert (await read(database, now=later + timedelta(days=1))).money.payments == 0
    assert (
        await read(database, now=later + timedelta(days=1), period=Period.ALL)
    ).money.payments == 1


async def test_inconsistent_restored_receipt_is_not_summed_or_converted_to_zero(journal):
    database = await setup(journal)
    await verify(journal)
    async with database.transaction() as connection:
        # Deliberately corrupt only this disposable bot fixture, retaining SQLite's amount check.
        await connection.execute("DROP TRIGGER payment_receipts_no_update")
        await connection.execute(
            "UPDATE payment_receipts SET order_amount_minor=8999,customer_fee_minor=1"
        )
    with pytest.raises(MonitoringUnavailable):
        await read(database)
