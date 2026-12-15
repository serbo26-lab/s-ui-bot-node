"""SQL source guards and read validation fail closed on mismatched durable proof."""

from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.applications import decisions
from sui_bot.applications.dispatch_models import DispatchCode
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.platega.verification import correlate_transaction
from sui_bot.payments.issuance.repository import InvoiceIntents
from sui_bot.payments.recovery import store as recovery
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import to_timestamp
from tests.application_fixtures import native_result, total
from tests.invoice_fixtures import PARAMETERS
from tests.test_application_dispatch import claim, run
from tests.test_application_dispatch import ready as ready
from tests.test_application_outcomes import negative, record
from tests.test_application_preparation import preparing as preparing
from tests.test_orders import NOW, reserve
from tests.test_orders import orders as orders
from tests.test_payment_evidence import observation


@pytest.mark.parametrize("field", ["customer_ref", "panel_id", "operation_id", "order_ref"])
async def test_native_decision_insert_rejects_mismatched_frozen_identity(ready, field):
    result = ready.panel.value.model_copy(update={field: "foreign-example"})
    body, fingerprint = decisions.encoded(result)
    async with ready.orders.database.connect() as connection:
        with pytest.raises(aiosqlite.IntegrityError, match="durable paid attempt"):
            await connection.execute(
                "INSERT INTO paid_application_decisions(attempt_id,result_json,result_hash,"
                "observed_at) VALUES(?,?,?,?)",
                (
                    ready.application.request.execution.attempt_id,
                    body,
                    fingerprint,
                    to_timestamp(NOW),
                ),
            )
    assert await total(ready, "paid_application_decisions") == 0


async def test_an_existing_commit_effect_cannot_be_substituted_on_later_read(ready):
    await record(ready, ready.panel.value)
    result = ready.panel.value
    changed = result.model_copy(
        update={
            "effect": result.effect.model_copy(
                update={"after": result.effect.after.model_copy(update={"expiry": 1_910_000_000})}
            )
        }
    )
    with pytest.raises(PanelError, match="command_receipt_conflict"):
        await record(ready, changed)
    assert await total(ready, "paid_application_decisions") == 1


async def test_a_rejected_decision_cannot_manufacture_native_commitment(ready):
    result = native_result(ready.application, ready.context, rejected=True)
    await record(ready, result)
    async with ready.orders.database.connect() as connection:
        with pytest.raises(aiosqlite.IntegrityError, match="checked committed attempt"):
            await connection.execute(
                "INSERT INTO paid_application_commits(order_id,decision_id) "
                "SELECT ?,id FROM paid_application_decisions",
                (ready.order.id,),
            )
    assert await total(ready, "paid_application_commits") == 0


async def test_known_provider_conflict_blocks_native_settlement_insertion(ready):
    await negative(ready)
    await record(ready, ready.panel.value, now=NOW + timedelta(seconds=2))
    async with ready.orders.database.connect() as connection:
        with pytest.raises(aiosqlite.IntegrityError, match="checked money"):
            await connection.execute(
                "INSERT INTO paid_application_settlements(order_id,settled_at) VALUES(?,?)",
                (ready.order.id, to_timestamp(NOW + timedelta(seconds=2))),
            )


async def test_both_native_admission_guards_remain_effective_after_settlement(ready):
    await record(ready, ready.panel.value)
    newer = await reserve(ready.orders, request="b" * 32)
    intents = InvoiceIntents(ready.orders.database)
    await intents.prepare(newer.id, ready.orders.customer, PARAMETERS, now=NOW)
    await negative(ready)
    async with ready.orders.database.connect() as connection:
        await connection.execute("DELETE FROM commercial_order_holds WHERE order_id=?", (newer.id,))
        with pytest.raises(aiosqlite.IntegrityError, match="Unresolved rights"):
            await connection.execute(
                "INSERT INTO commercial_order_holds(customer_ref,order_id) VALUES(?,?)",
                (ready.orders.customer, newer.id),
            )
        await connection.rollback()
        with pytest.raises(aiosqlite.IntegrityError, match="Unresolved rights"):
            await connection.execute(
                "UPDATE invoice_creation_intents SET phase='requested',started_at=prepared_at "
                "WHERE order_id=?",
                (newer.id,),
            )
        await connection.rollback()


async def test_manual_checked_conflict_uses_the_same_money_barrier(ready):
    evidence = correlate_transaction(
        ready.reference.expected, observation(ready, status="REFUNDED")
    )
    async with ready.orders.database.transaction() as connection:
        await recovery.append(connection, ready.order.id, evidence, 100, NOW + timedelta(seconds=1))
    outcome = await record(ready, ready.panel.value, now=NOW + timedelta(seconds=2))
    assert outcome.financial_review
    assert outcome.settled_at is None
    assert await total(ready, "paid_application_commits") == 1


async def test_corrupted_financial_evidence_cannot_be_treated_as_clean_money(ready):
    await negative(ready)
    async with ready.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER platega_read_no_update")
        await connection.execute(
            "UPDATE platega_reconciliation_reads SET evidence_hash=?", ("a" * 64,)
        )
    with pytest.raises(RuntimeError, match="integrity differs"):
        await run(ready)
    assert ready.panel.calls == []


async def test_missing_lane_after_restore_never_reconstructs_send_permission(ready):
    selected = await claim(ready)
    async with ready.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER paid_application_lane_release")
        await connection.execute("DELETE FROM paid_application_lanes")
    with pytest.raises(StoredDataError, match="no subscription lane"):
        await ready.dispatch.authorize_send(selected, now=NOW)
    ready.times[0] += timedelta(seconds=121)
    with pytest.raises(StoredDataError, match="no subscription lane"):
        await run(ready)
    assert ready.panel.calls == []


async def test_forged_scheduler_completion_cannot_clear_a_different_claim(ready):
    selected = await claim(ready)
    from dataclasses import replace

    forged = replace(selected, token="a" * 32)
    assert not await ready.dispatch.failed(forged, DispatchCode.NOT_FOUND, now=NOW, review=True)
    assert await total(ready, "paid_application_commits") == 0
