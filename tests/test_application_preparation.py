"""Real money/quote guards atomically freeze initial work without sending a command."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import aiosqlite
import pytest

from sui_bot.applications.models import ApplicationReviewRequired, ApplicationUnpaid
from sui_bot.applications.repository import PaidApplications
from sui_bot.integrations.panel.command_results import EntitlementContext
from sui_bot.orders.models import OrderKind, OrderUnavailable
from sui_bot.payments.repository import PaymentEvidenceLedger
from sui_bot.storage.errors import StoredDataError
from tests.test_orders import NOW, reserve
from tests.test_orders import orders as orders
from tests.test_payment_evidence import MERCHANT, TRANSACTION, verify


@pytest.fixture
async def preparing(orders):
    order = await reserve(orders, kind=OrderKind.RENEW)
    ledger = PaymentEvidenceLedger(orders.database)
    reference = await ledger.register(order.id, orders.customer, TRANSACTION, MERCHANT, now=NOW)
    return SimpleNamespace(
        orders=orders,
        order=order,
        ledger=ledger,
        reference=reference,
        applications=PaidApplications(orders.database),
        context=context_for(order),
    )


def context_for(order):
    return EntitlementContext(
        customer_ref=order.customer_ref,
        subscription_id=order.snapshot.subscription_id,
        access_profile_id=order.snapshot.profile_id,
        profile_revision=order.snapshot.profile_revision,
        kind="paid",
        access={
            "revision": order.snapshot.subscription_revision,
            "enabled": True,
            "expiry": 0,
            "volume": 0,
            "auto_reset": False,
            "reset_days": 0,
            "next_reset": 0,
            "control_known": True,
            "restricted": False,
            "activation_due": False,
        },
    )


async def prepare(value, context=None):
    return await value.applications.prepare_initial(
        value.order.id, value.orders.customer, context or value.context, now=NOW
    )


async def count(value, table):
    assert table in {"paid_application_intents", "paid_application_attempts"}
    async with (
        value.orders.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM " + table) as cursor,
    ):
        return (await cursor.fetchone())[0]


async def test_unverified_invoice_does_not_prepare_any_native_work(preparing):
    with pytest.raises(ApplicationUnpaid):
        await prepare(preparing)
    assert await count(preparing, "paid_application_intents") == 0
    assert await count(preparing, "paid_application_attempts") == 0
    assert (
        await preparing.orders.ledger.active(preparing.orders.customer)
    ).id == preparing.order.id


async def test_prepared_work_preserves_money_hold_and_exact_original_attempt(preparing):
    receipt = await verify(preparing)
    first = await prepare(preparing)
    changed = preparing.context.model_copy(update={"profile_revision": 99})
    replay = await prepare(preparing, changed)
    assert replay == first
    assert first.request.command.order_ref == preparing.order.id
    assert first.request.command.operation_id == preparing.order.id
    assert await count(preparing, "paid_application_intents") == 1
    assert await count(preparing, "paid_application_attempts") == 1
    assert await preparing.ledger.receipt(preparing.order.id, preparing.orders.customer) == receipt
    assert (
        await preparing.orders.ledger.active(preparing.orders.customer)
    ).id == preparing.order.id


async def test_parallel_preparation_retains_one_immutable_attempt(preparing):
    await verify(preparing)
    first, second = await asyncio.gather(prepare(preparing), prepare(preparing))
    assert first == second
    assert await count(preparing, "paid_application_attempts") == 1


async def test_wrong_owner_and_changed_quote_cannot_create_work(preparing):
    await verify(preparing)
    with pytest.raises(OrderUnavailable):
        await preparing.applications.prepare_initial(
            preparing.order.id, preparing.orders.other, preparing.context, now=NOW
        )
    changed = preparing.context.model_copy(
        update={"access": preparing.context.access.model_copy(update={"revision": 99})}
    )
    with pytest.raises(ApplicationReviewRequired):
        await prepare(preparing, changed)
    assert await count(preparing, "paid_application_intents") == 0


async def test_initial_attempt_insert_failure_rolls_back_its_intention(preparing):
    await verify(preparing)
    async with preparing.orders.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_initial_attempt BEFORE INSERT ON paid_application_attempts "
            "BEGIN SELECT RAISE(ABORT,'synthetic write failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError):
        await prepare(preparing)
    assert await count(preparing, "paid_application_intents") == 0
    assert await count(preparing, "paid_application_attempts") == 0
    assert await preparing.ledger.receipt(preparing.order.id, preparing.orders.customer) is not None


async def test_native_guards_keep_application_identity_and_original_quote(preparing):
    await verify(preparing)
    first = await prepare(preparing)
    async with preparing.orders.database.connect() as connection:
        for statement in (
            "DELETE FROM paid_application_intents",
            "DELETE FROM paid_application_attempts",
            "UPDATE paid_application_attempts SET expected_revision=99",
            "UPDATE paid_application_intents SET command_hash='changed'",
        ):
            with pytest.raises(aiosqlite.IntegrityError):
                await connection.execute(statement)
            await connection.rollback()
    assert await prepare(preparing) == first


async def test_missing_attempt_is_integrity_failure_and_not_a_fresh_send(preparing):
    await verify(preparing)
    await prepare(preparing)
    async with preparing.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER paid_application_attempt_no_delete")
        await connection.execute("DELETE FROM paid_application_attempts")
    with pytest.raises(StoredDataError, match="no durable attempt"):
        await prepare(preparing)
    assert await count(preparing, "paid_application_attempts") == 0


async def test_corrupted_body_cannot_be_rebuilt_from_later_inputs(preparing):
    await verify(preparing)
    await prepare(preparing)
    async with preparing.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER paid_application_attempt_no_update")
        await connection.execute(
            "UPDATE paid_application_attempts SET request_json=json_set(request_json,"
            "'$.command.renew.days',45)"
        )
    with pytest.raises(StoredDataError):
        await preparing.applications.prepare_initial(
            preparing.order.id,
            preparing.orders.customer,
            preparing.context,
            now=NOW + timedelta(days=1),
        )
