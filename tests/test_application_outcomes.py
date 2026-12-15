"""Real SQL retains money, immutable native proof and only the matching hold."""

import asyncio
from datetime import timedelta

import aiosqlite
import pytest
from pydantic import ValidationError

from sui_bot.applications.outcomes import PaidApplicationResults
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.orders.models import ActiveOrderConflict, OrderUnavailable
from sui_bot.payments.obligations.models import PaidObligationConflict
from sui_bot.storage.errors import StoredDataError
from tests.application_fixtures import native_result, total
from tests.reconciliation_fixtures import system
from tests.test_application_preparation import context_for, prepare
from tests.test_application_preparation import preparing as preparing
from tests.test_orders import NOW, reserve
from tests.test_orders import orders as orders
from tests.test_payment_evidence import Reader, observation, verify


async def record(value, result, *, now=NOW):
    return await PaidApplicationResults(value.orders.database).record(
        value.order.id, value.orders.customer, result, now=now
    )


async def negative(value, *, status="REFUNDED", now=NOW + timedelta(seconds=1)):
    context = system(value, reader=Reader(observation(value, status=status)))
    context.times[0] = now
    return await context.service.run(value.reference.expected.transaction_id)


async def test_checked_commit_resolves_admission_but_preserves_all_money_and_terms(preparing):
    receipt = await verify(preparing)
    prepared = await prepare(preparing)
    result = native_result(prepared, preparing.context)
    outcome = await record(preparing, result)
    assert outcome.result == result
    assert outcome.settled_at == NOW
    assert not outcome.financial_review
    assert outcome.result.propagation.local_state == "pending"
    assert await total(preparing, "paid_application_commits") == 1
    assert await total(preparing, "paid_application_settlements") == 1
    assert await total(preparing, "paid_order_obligations") == 1
    assert await total(preparing, "payment_receipts") == 1
    assert await preparing.orders.ledger.active(preparing.orders.customer) is None
    assert await preparing.ledger.receipt(preparing.order.id, preparing.orders.customer) == receipt
    assert (await reserve(preparing.orders, request="b" * 32)).id != preparing.order.id


async def test_parallel_replay_records_one_proof_and_releases_no_newer_hold(preparing):
    await verify(preparing)
    prepared = await prepare(preparing)
    result = native_result(prepared, preparing.context)
    first, second = await asyncio.gather(record(preparing, result), record(preparing, result))
    assert first == second
    newer = await reserve(preparing.orders, request="b" * 32)
    assert await record(preparing, result, now=NOW + timedelta(days=1)) == first
    assert (await preparing.orders.ledger.active(preparing.orders.customer)).id == newer.id
    assert await total(preparing, "paid_application_decisions") == 1


async def test_delivery_updates_do_not_repeat_or_undo_a_native_commit(preparing):
    await verify(preparing)
    prepared = await prepare(preparing)
    original = native_result(prepared, preparing.context)
    await record(preparing, original)
    changed = original.model_copy(
        update={
            "propagation": original.propagation.model_copy(
                update={"local_state": "applied", "remote_state": "unavailable"}
            )
        }
    )
    result = await record(preparing, changed, now=NOW + timedelta(seconds=1))
    assert result.settled_at == NOW
    assert result.result.propagation.remote_state == "unavailable"
    assert await total(preparing, "paid_application_decisions") == 2
    assert await total(preparing, "paid_application_commits") == 1
    assert await total(preparing, "paid_application_settlements") == 1


async def test_rejection_retains_unresolved_paid_rights_and_the_hold(preparing):
    await verify(preparing)
    prepared = await prepare(preparing)
    outcome = await record(preparing, native_result(prepared, preparing.context, rejected=True))
    assert outcome.settled_at is None
    assert await total(preparing, "paid_application_commits") == 0
    with pytest.raises(ActiveOrderConflict):
        await reserve(preparing.orders, request="b" * 32)
    assert (
        await preparing.orders.ledger.active(preparing.orders.customer)
    ).id == preparing.order.id


@pytest.mark.parametrize(
    "field,value", [("customer_ref", "other-owner"), ("command_hash", "a" * 64)]
)
async def test_uncorrelated_native_reply_cannot_resolve_money(preparing, field, value):
    await verify(preparing)
    prepared = await prepare(preparing)
    result = native_result(prepared, preparing.context).model_copy(update={field: value})
    with pytest.raises(PanelError, match="command_receipt_mismatch"):
        await record(preparing, result)
    assert await total(preparing, "paid_application_decisions") == 0
    assert await total(preparing, "commercial_order_holds") == 1


async def test_nested_copied_bool_cannot_bypass_exact_native_revision(preparing):
    await verify(preparing)
    prepared = await prepare(preparing)
    result = native_result(prepared, preparing.context)
    changed = result.model_copy(
        update={"attempt": result.attempt.model_copy(update={"before_revision": True})}
    )
    with pytest.raises(ValidationError):
        await record(preparing, changed)
    assert await total(preparing, "paid_application_decisions") == 0


async def test_a_rejected_attempt_cannot_be_substituted_for_a_later_commit(preparing):
    await verify(preparing)
    prepared = await prepare(preparing)
    committed = native_result(prepared, preparing.context)
    rejected = native_result(prepared, preparing.context, rejected=True)
    mixed = committed.model_copy(update={"attempt": rejected.attempt})
    outcome = await record(preparing, mixed)
    assert outcome.result.operation_state == "committed"
    assert outcome.settled_at is None
    assert await total(preparing, "paid_application_commits") == 0


async def test_already_recorded_attempt_decision_cannot_change(preparing):
    await verify(preparing)
    prepared = await prepare(preparing)
    await record(preparing, native_result(prepared, preparing.context, rejected=True))
    with pytest.raises(PanelError, match="command_receipt_conflict"):
        await record(preparing, native_result(prepared, preparing.context))
    assert await total(preparing, "paid_application_decisions") == 1


async def test_hold_release_failure_rolls_back_local_result_and_can_recover_it(preparing):
    await verify(preparing)
    prepared = await prepare(preparing)
    result = native_result(prepared, preparing.context)
    async with preparing.orders.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER fail_release BEFORE DELETE ON commercial_order_holds "
            "BEGIN SELECT RAISE(ABORT,'synthetic release failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError, match="synthetic release failure"):
        await record(preparing, result)
    assert await total(preparing, "paid_application_decisions") == 0
    assert await total(preparing, "paid_application_commits") == 0
    assert await total(preparing, "commercial_order_holds") == 1
    async with preparing.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER fail_release")
    assert (await record(preparing, result)).settled_at == NOW


@pytest.mark.parametrize("status", ["REFUNDED", "DISPUTED", "PENDING", "UNKNOWN"])
async def test_later_checked_financial_conflict_keeps_technical_proof_without_settlement(
    preparing, status
):
    receipt = await verify(preparing)
    prepared = await prepare(preparing)
    await negative(preparing, status=status)
    outcome = await record(
        preparing, native_result(prepared, preparing.context), now=NOW + timedelta(seconds=2)
    )
    assert outcome.financial_review
    assert outcome.settled_at is None
    assert await total(preparing, "paid_application_commits") == 1
    assert await total(preparing, "paid_application_settlements") == 0
    assert await preparing.ledger.receipt(preparing.order.id, preparing.orders.customer) == receipt
    assert await total(preparing, "commercial_order_holds") == 1


async def test_new_provider_conflict_after_settlement_reinstates_admission_barrier(preparing):
    await verify(preparing)
    prepared = await prepare(preparing)
    result = native_result(prepared, preparing.context)
    await record(preparing, result)
    await negative(preparing)
    outcome = await record(preparing, result, now=NOW + timedelta(seconds=2))
    assert outcome.settled_at == NOW
    assert outcome.financial_review
    with pytest.raises(PaidObligationConflict):
        await reserve(preparing.orders, request="b" * 32)


async def test_late_payment_settlement_preserves_a_replacement_order_hold(preparing):
    context = system(preparing, reader=Reader(observation(preparing, status="CANCELED")))
    await context.service.run(preparing.reference.expected.transaction_id)
    newer = await reserve(preparing.orders, request="b" * 32)
    later = NOW + timedelta(seconds=20)
    await verify(preparing, now=later)
    prepared = await preparing.applications.prepare_initial(
        preparing.order.id, preparing.orders.customer, context_for(preparing.order), now=later
    )
    outcome = await record(
        preparing, native_result(prepared, preparing.context, now=later), now=later
    )
    assert outcome.settled_at == later
    assert not outcome.financial_review
    assert (await preparing.orders.ledger.active(preparing.orders.customer)).id == newer.id


async def test_wrong_owner_and_unprepared_outcome_cannot_record_a_result(preparing):
    await verify(preparing)
    prepared = await prepare(preparing)
    result = native_result(prepared, preparing.context)
    with pytest.raises(OrderUnavailable):
        await PaidApplicationResults(preparing.orders.database).record(
            preparing.order.id, preparing.orders.other, result, now=NOW
        )
    async with preparing.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER paid_application_attempt_no_delete")
        await connection.execute("DELETE FROM paid_application_attempts")
    with pytest.raises(StoredDataError):
        await record(preparing, result)


@pytest.mark.parametrize(
    "table",
    ["paid_application_decisions", "paid_application_commits", "paid_application_settlements"],
)
async def test_native_sql_cannot_replace_update_or_delete_success_evidence(preparing, table):
    await verify(preparing)
    prepared = await prepare(preparing)
    await record(preparing, native_result(prepared, preparing.context))
    async with preparing.orders.database.connect() as connection:
        for statement in (
            "DELETE FROM " + table,
            "UPDATE "
            + table
            + " SET "
            + ("id=id" if table.endswith("decisions") else "order_id=order_id"),
            "INSERT OR REPLACE INTO " + table + " SELECT * FROM " + table,
        ):
            with pytest.raises(aiosqlite.IntegrityError):
                await connection.execute(statement)
            await connection.rollback()
