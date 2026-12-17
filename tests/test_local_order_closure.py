"""Only a never-requested invoice can release its own global creation hold."""

import asyncio
from datetime import timedelta

import aiosqlite
import pytest
from pydantic import ValidationError

from sui_bot.features.models import Feature
from sui_bot.orders.closure.models import OrderClosureUnsafe
from sui_bot.orders.closure.service import LocalOrderClosure
from sui_bot.orders.models import Charge, OrderDisabled, OrderUnavailable
from sui_bot.payments.issuance.models import InvoiceUnavailable
from sui_bot.payments.models import PaymentUnavailable
from sui_bot.payments.reading.models import PaymentKnowledge
from sui_bot.payments.reading.repository import FinancialOrders
from tests.invoice_fixtures import get, issue
from tests.invoice_fixtures import issuance as issuance
from tests.recovery_fixtures import claim, observation
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_orders import reserve, snapshot
from tests.test_payment_evidence import MERCHANT, TRANSACTION, Reader


async def close(orders, selected, *, actor=100, now=NOW):
    return await LocalOrderClosure(orders.database).abandon(actor, selected.id, now=now)


async def closure_count(orders):
    async with (
        orders.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM commercial_order_closures") as cursor,
    ):
        return (await cursor.fetchone())[0]


async def test_order_without_invoice_can_close_without_erasing_purchased_history(orders):
    selected = await reserve(orders)
    result = await close(orders, selected)
    assert result.order_id == selected.id
    assert result.actor_id == 100
    assert result.closed_at == NOW
    assert await orders.ledger.get(selected.id, orders.customer) == selected
    assert await orders.ledger.active(orders.customer) is None
    view = await FinancialOrders(orders.database).get(selected.id, orders.customer)
    assert view.closure == result
    assert view.knowledge == PaymentKnowledge.NOT_REQUESTED
    assert not view.held
    assert view.creation is view.reference is view.receipt is None


async def test_prepared_invoice_stays_frozen_but_can_never_be_sent_after_closure(issuance):
    result = await close(issuance.orders, issuance.order)
    assert (await get(issuance)) == issuance.prepared
    with pytest.raises(InvoiceUnavailable):
        await issue(issuance)
    assert issuance.creator.calls == []
    assert await close(issuance.orders, issuance.order, now=NOW + timedelta(days=1)) == result
    assert await closure_count(issuance.orders) == 1


@pytest.mark.parametrize("phase", ["requested", "unknown", "issued", "reference", "paid"])
async def test_claimed_or_referenced_invoice_cannot_be_closed_even_after_long_delay(
    issuance, phase
):
    if phase == "issued":
        await issue(issuance)
    elif phase in {"requested", "unknown"}:
        await claim(issuance, unknown=phase == "unknown")
    else:
        await issuance.payments.register(
            issuance.order.id, issuance.orders.customer, TRANSACTION, MERCHANT, now=NOW
        )
        if phase == "paid":
            await issuance.payments.verify(
                issuance.order.id,
                issuance.orders.customer,
                Reader(observation(issuance)),
                now=NOW,
            )
    much_later = NOW + timedelta(days=90)
    with pytest.raises(OrderClosureUnsafe):
        await close(issuance.orders, issuance.order, now=much_later)
    assert await closure_count(issuance.orders) == 0
    assert (await issuance.orders.ledger.active(issuance.orders.customer)).id == issuance.order.id


@pytest.mark.parametrize("actor", [200, 300])
@pytest.mark.parametrize("already_closed", [False, True])
async def test_wrong_or_unknown_actor_cannot_close_or_replay_another_customer_order(
    orders, actor, already_closed
):
    selected = await reserve(orders)
    if already_closed:
        await close(orders, selected)
    with pytest.raises(OrderUnavailable):
        await close(orders, selected, actor=actor)
    assert await closure_count(orders) == int(already_closed)


@pytest.mark.parametrize("actor", [0, -1, True, "100"])
async def test_actor_identity_is_strict_and_invalid_input_does_not_release_a_hold(orders, actor):
    selected = await reserve(orders)
    with pytest.raises(ValidationError):
        await close(orders, selected, actor=actor)
    assert await orders.ledger.active(orders.customer) == selected
    assert await closure_count(orders) == 0


async def test_replay_preserves_a_newer_order_hold_and_original_source_identity(orders):
    selected = await reserve(orders)
    result = await close(orders, selected)
    newer = await reserve(orders, request="b" * 32)
    assert await reserve(orders) == selected
    assert await close(orders, selected) == result
    assert await orders.ledger.active(orders.customer) == newer
    assert await closure_count(orders) == 1


async def test_missing_hold_is_not_invented_proof_that_an_order_was_safely_closed(orders):
    selected = await reserve(orders)
    async with orders.database.transaction() as connection:
        await connection.execute("DELETE FROM commercial_order_holds")
    with pytest.raises(OrderClosureUnsafe):
        await close(orders, selected)
    assert await closure_count(orders) == 0


async def test_free_order_requires_its_application_policy_instead_of_unpaid_closure(orders):
    purchased = snapshot().model_copy(
        update={"charge": Charge(base_minor=10000, discount_minor=10000)}
    )
    selected = await reserve(orders, purchased=purchased)
    with pytest.raises(OrderClosureUnsafe):
        await close(orders, selected)
    assert await orders.ledger.active(orders.customer) == selected
    from sui_bot.storage.timestamps import to_timestamp

    closed_at = to_timestamp(NOW)
    async with orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError, match="requires an unrequested invoice"):
            await connection.execute(
                "INSERT INTO commercial_order_closures(order_id,actor_id,reason,closed_at) "
                "VALUES(?,100,'not_requested',?)",
                (selected.id, closed_at),
            )


async def test_disabled_new_sales_do_not_prevent_closure_but_still_block_new_reservation(orders):
    selected = await reserve(orders)
    state = await orders.policy.get()
    await orders.policy.configure(Feature.CATALOG, False, expected_revision=state.revision)
    await close(orders, selected)
    with pytest.raises(OrderDisabled):
        await reserve(orders, request="b" * 32)
    assert await reserve(orders) == selected


async def test_closure_cannot_predate_creation(orders):
    selected = await reserve(orders)
    too_early = NOW - timedelta(microseconds=1)
    with pytest.raises(ValueError, match="before its creation"):
        await close(orders, selected, now=too_early)
    assert await orders.ledger.active(orders.customer) == selected


async def test_duplicate_and_parallel_closure_commit_once_and_allow_one_new_order(orders):
    selected = await reserve(orders)
    first, second = await asyncio.gather(close(orders, selected), close(orders, selected))
    assert first == second
    newer = await reserve(orders, request="b" * 32)
    assert await close(orders, selected) == first
    assert await orders.ledger.active(orders.customer) == newer
    assert await closure_count(orders) == 1


@pytest.mark.parametrize("first", ["claim", "close"])
async def test_native_race_between_external_create_claim_and_closure_never_releases_sent_order(
    issuance, first
):
    operations = {
        "claim": lambda: issue(issuance),
        "close": lambda: close(issuance.orders, issuance.order),
    }
    results = await asyncio.gather(
        operations[first](),
        operations["close" if first == "claim" else "claim"](),
        return_exceptions=True,
    )
    assert sum(isinstance(value, Exception) for value in results) == 1
    if issuance.creator.calls:
        assert await closure_count(issuance.orders) == 0
        assert (
            await issuance.orders.ledger.active(issuance.orders.customer)
        ).id == issuance.order.id
        assert any(isinstance(value, OrderClosureUnsafe) for value in results)
    else:
        assert await closure_count(issuance.orders) == 1
        assert await issuance.orders.ledger.active(issuance.orders.customer) is None
        assert any(isinstance(value, InvoiceUnavailable) for value in results)


async def test_failed_release_rolls_back_closure_and_retains_hold_for_retry(orders):
    selected = await reserve(orders)
    async with orders.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER fail_release BEFORE DELETE ON commercial_order_holds "
            "BEGIN SELECT RAISE(ABORT,'Synthetic release failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError, match="Synthetic release failure"):
        await close(orders, selected)
    assert await closure_count(orders) == 0
    assert await orders.ledger.active(orders.customer) == selected
    async with orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER fail_release")
    await close(orders, selected)
    assert await orders.ledger.active(orders.customer) is None


@pytest.mark.parametrize("cancelled", [False, True])
async def test_failed_or_cancelled_commit_preserves_both_original_facts(
    orders, monkeypatch, cancelled
):
    selected = await reserve(orders)
    entered = asyncio.Event()

    async def blocked_commit(connection):
        entered.set()
        if cancelled:
            await asyncio.Future()
        raise aiosqlite.OperationalError("Synthetic commit failure")

    with monkeypatch.context() as changes:
        changes.setattr(aiosqlite.Connection, "commit", blocked_commit)
        task = asyncio.create_task(close(orders, selected))
        await asyncio.wait_for(entered.wait(), 2)
        if cancelled:
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancelled else aiosqlite.OperationalError):
            await task
    assert await closure_count(orders) == 0
    assert await orders.ledger.active(orders.customer) == selected


async def test_native_guards_keep_closure_immutable_and_prevent_a_later_create_claim(issuance):
    await close(issuance.orders, issuance.order)
    for sql in (
        "UPDATE commercial_order_closures SET closed_at=closed_at+1",
        "DELETE FROM commercial_order_closures",
        "UPDATE invoice_creation_intents SET phase='requested',started_at=prepared_at",
    ):
        async with issuance.orders.database.transaction() as connection:
            with pytest.raises(aiosqlite.IntegrityError):
                await connection.execute(sql)
    assert await closure_count(issuance.orders) == 1
    assert await issuance.orders.ledger.active(issuance.orders.customer) is None


async def test_an_unclaimed_closed_order_cannot_adopt_an_unrelated_transaction(
    issuance,
):
    result = await close(issuance.orders, issuance.order)
    newer = await reserve(issuance.orders, request="b" * 32)
    with pytest.raises(PaymentUnavailable):
        await issuance.payments.register(
            issuance.order.id, issuance.orders.customer, TRANSACTION, MERCHANT, now=NOW
        )
    view = await FinancialOrders(issuance.orders.database).get(
        issuance.order.id, issuance.orders.customer
    )
    assert view.knowledge == PaymentKnowledge.NOT_REQUESTED
    assert view.receipt is view.reference is None
    assert view.closure == result
    assert await close(issuance.orders, issuance.order) == result
    assert await issuance.orders.ledger.active(issuance.orders.customer) == newer


@pytest.mark.parametrize("invalid", ["actor", "time", "claimed", "reference", "hold"])
async def test_native_insert_guard_rejects_missing_proof_even_without_service(issuance, invalid):
    from sui_bot.storage.timestamps import to_timestamp

    if invalid == "claimed":
        await claim(issuance)
    elif invalid == "reference":
        await issuance.payments.register(
            issuance.order.id, issuance.orders.customer, TRANSACTION, MERCHANT, now=NOW
        )
    elif invalid == "hold":
        async with issuance.orders.database.transaction() as connection:
            await connection.execute("DELETE FROM commercial_order_holds")
    actor = 200 if invalid == "actor" else 100
    stamp = to_timestamp(NOW) - int(invalid == "time")
    async with issuance.orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError, match="requires an unrequested invoice"):
            await connection.execute(
                "INSERT INTO commercial_order_closures(order_id,actor_id,reason,closed_at) "
                "VALUES(?,?,'not_requested',?)",
                (issuance.order.id, actor, stamp),
            )
    assert await closure_count(issuance.orders) == 0


@pytest.mark.parametrize("corruption", ["owner", "date", "overflow"])
async def test_corrupted_closure_cannot_be_exposed_as_an_owned_valid_fact(orders, corruption):
    from sui_bot.storage.errors import StoredDataError
    from sui_bot.storage.timestamps import to_timestamp

    selected = await reserve(orders)
    await close(orders, selected)
    async with orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER order_closure_no_update")
        await connection.execute(
            "UPDATE commercial_order_closures SET actor_id=?,closed_at=?",
            (
                200 if corruption == "owner" else 100,
                2**63 - 1
                if corruption == "overflow"
                else to_timestamp(NOW) - int(corruption == "date"),
            ),
        )
    repository = FinancialOrders(orders.database)
    with pytest.raises(StoredDataError, match="Stored order closure"):
        await repository.get(selected.id, orders.customer)


async def test_staff_unsent_decision_records_real_actor(orders):
    from sui_bot.orders.closure import staff
    from sui_bot.users.models import TelegramIdentity
    from sui_bot.users.repository import CustomerRepository

    await CustomerRepository(orders.database).observe(
        TelegramIdentity(telegram_id=222, username=None, first_name="Staff"), NOW
    )
    item = await reserve(orders)
    with pytest.raises(OrderClosureUnsafe):
        await staff.close(orders.database, lambda _: False, 222, item.id, orders.customer, NOW)
    await staff.close(orders.database, lambda x: x == 222, 222, item.id, orders.customer, NOW)
    value = await FinancialOrders(orders.database).get(item.id, orders.customer)
    assert value.closure.actor_id == 222
    assert not value.held
    assert not value.receipt
