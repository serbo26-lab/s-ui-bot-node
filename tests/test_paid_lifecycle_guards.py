"""Native proof/admission guards and historical evidence cannot be bypassed."""

import asyncio
import hashlib
import json
from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.integrations.platega.verification import correlate_transaction
from sui_bot.orders.closure import provider
from sui_bot.orders.models import ActiveOrderConflict
from sui_bot.payments.issuance.service import InvoiceIssuer
from sui_bot.payments.models import PaymentReferenceConflict
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.payments.reconciliation import observations
from sui_bot.payments.reconciliation.models import Code
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import to_timestamp
from tests.invoice_fixtures import issuance as issuance
from tests.invoice_fixtures import issue, result
from tests.paid_lifecycle_fixtures import canceled, replacement, total
from tests.reconciliation_fixtures import enqueue, system
from tests.recovery_fixtures import observation
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_orders import reserve
from tests.test_paid_lifecycle import late_payment, view
from tests.test_payment_evidence import OTHER, TRANSACTION
from tests.test_platega_client import settings as settings


async def test_money_after_create_claim_does_not_discard_its_already_authorized_result(
    issuance, settings
):
    context = await canceled(issuance)
    next_invoice = await replacement(issuance)
    context.times[0] = NOW + timedelta(seconds=3)
    calls = []

    class LateMoneyCreator:
        async def create(self, request, *, content):
            intent = await next_invoice.intents.get(next_invoice.order.id, issuance.orders.customer)
            assert intent.phase == "requested"
            calls.append(request)
            await enqueue(issuance, settings)
            context.times[0] = (await context.work.get(TRANSACTION)).next_attempt_at
            context.reader.value = observation(issuance)
            assert (await context.service.run(TRANSACTION)).receipt is not None
            return result(transaction_id=OTHER)

    issuer = InvoiceIssuer(next_invoice.intents, LateMoneyCreator(), clock=lambda: context.times[0])
    async with asyncio.timeout(10):
        sent = await issuer.issue(next_invoice.order.id, issuance.orders.customer)
    saved = await next_invoice.intents.get(next_invoice.order.id, issuance.orders.customer)
    assert saved.phase == "issued"
    assert saved.invoice == sent
    assert str(sent.transaction_id) == OTHER
    assert len(calls) == 1
    assert await issuer.issue(next_invoice.order.id, issuance.orders.customer) == sent
    assert len(calls) == 1
    assert (await view(issuance)).obligation is not None
    assert (
        await issuance.orders.ledger.active(issuance.orders.customer)
    ).id == next_invoice.order.id


@pytest.mark.parametrize("action", ["UPDATE", "DELETE"])
async def test_paid_application_identity_is_immutable(issuance, action):
    context = await canceled(issuance)
    await late_payment(issuance, context)
    sql = (
        "UPDATE paid_order_obligations SET created_at=created_at+1"
        if action == "UPDATE"
        else "DELETE FROM paid_order_obligations"
    )
    async with issuance.orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute(sql)
    assert await total(issuance, "paid_order_obligations") == 1


async def test_native_claim_guard_rejects_rebilling_even_without_service_preflight(issuance):
    context = await canceled(issuance)
    next_invoice = await replacement(issuance)
    await late_payment(issuance, context)
    async with issuance.orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError, match="rights"):
            await connection.execute(
                "UPDATE invoice_creation_intents SET phase='requested',started_at=prepared_at "
                "WHERE order_id=?",
                (next_invoice.order.id,),
            )
    assert (
        await next_invoice.intents.get(next_invoice.order.id, issuance.orders.customer)
    ).phase == "prepared"
    assert next_invoice.creator.calls == []


async def test_native_hold_guard_does_not_depend_on_application_preflight(issuance):
    context = await canceled(issuance)
    await late_payment(issuance, context)
    async with issuance.orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError, match="rights"):
            await connection.execute(
                "INSERT INTO commercial_order_holds(customer_ref,order_id) VALUES(?,?)",
                (issuance.orders.customer, issuance.order.id),
            )


@pytest.mark.parametrize("held", [False, True])
async def test_fresh_canceled_proof_recovers_missing_slot_without_touching_sibling(issuance, held):
    context = await canceled(issuance)
    sibling = (await replacement(issuance)).order if held else None
    async with issuance.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER order_closure_no_delete")
        await connection.execute("DELETE FROM commercial_order_closures")
    with pytest.raises(ActiveOrderConflict):
        await reserve(issuance.orders, request="c" * 32)
    context.times[0] = (await context.work.get(TRANSACTION)).next_attempt_at
    await context.service.run(TRANSACTION)
    assert (await view(issuance)).closure.reason == "provider_canceled"
    assert await issuance.orders.ledger.active(issuance.orders.customer) == sibling


@pytest.mark.parametrize("invalid", ["pending", "foreign_claim", "amount", "new_generation"])
async def test_native_provider_proof_requires_current_fence_charge_and_canceled_status(
    issuance, settings, invalid
):
    await issue(issuance)
    context = system(issuance)
    selected = await context.work.claim(now=context.times[0])
    reference = await issuance.payments.reference(issuance.order.id, issuance.orders.customer)
    observed = observation(issuance, status="PENDING" if invalid == "pending" else "CANCELED")
    evidence = correlate_transaction(reference.expected, observed)
    if invalid == "amount":
        evidence = evidence.model_copy(update={"order_amount_minor": 1})
    if invalid == "foreign_claim":
        from dataclasses import replace

        selected = replace(selected, token="f" * 32)
    if invalid == "new_generation":
        await enqueue(issuance, settings)
    stamp = to_timestamp(context.times[0])
    async with issuance.orders.database.transaction() as connection:
        attempt = await observations.record(
            connection,
            selected,
            Code.MATCHED,
            context.times[0],
            order_id=issuance.order.id,
            evidence=evidence,
        )
        with pytest.raises(aiosqlite.IntegrityError, match="independently canceled"):
            await connection.execute(
                "INSERT INTO commercial_order_closures(order_id,reason,closed_at,provider_read_id) "
                "VALUES(?,'provider_canceled',?,?)",
                (issuance.order.id, stamp, attempt.id),
            )
    assert (await issuance.orders.ledger.active(issuance.orders.customer)).id == issuance.order.id


async def test_transaction_helper_rejects_a_proof_for_a_different_claim(issuance):
    from dataclasses import replace

    await issue(issuance)
    context = system(issuance)
    selected = await context.work.claim(now=context.times[0])
    reference = await issuance.payments.reference(issuance.order.id, issuance.orders.customer)
    evidence = correlate_transaction(reference.expected, observation(issuance, status="CANCELED"))
    foreign = replace(selected, token="f" * 32)
    async with issuance.orders.database.transaction() as connection:
        attempt = await observations.record(
            connection,
            foreign,
            Code.MATCHED,
            context.times[0],
            order_id=issuance.order.id,
            evidence=evidence,
        )
        with pytest.raises(PaymentReferenceConflict):
            await provider.close_canceled(
                connection, selected, reference, attempt, context.times[0]
            )
    assert (await view(issuance)).closure is None


@pytest.mark.parametrize(
    "corruption",
    ["missing_proof", "proof_hash", "proof_status", "proof_payload", "reason", "actor"],
)
async def test_historical_closure_proof_is_checked_even_after_a_newer_valid_provider_read(
    issuance, corruption
):
    context = await canceled(issuance)
    proof_id = (await view(issuance)).closure.provider_read_id
    context.times[0] = (await context.work.get(TRANSACTION)).next_attempt_at
    context.reader.value = observation(issuance, status="PENDING")
    await context.service.run(TRANSACTION)
    async with issuance.orders.database.connect() as connection:
        await connection.execute("PRAGMA foreign_keys=OFF")
        await connection.execute("PRAGMA ignore_check_constraints=ON")
        await connection.execute("DROP TRIGGER order_closure_no_update")
        await connection.execute("DROP TRIGGER platega_read_no_update")
        if corruption == "missing_proof":
            await connection.execute(
                "UPDATE commercial_order_closures SET provider_read_id=?", ("f" * 32,)
            )
        elif corruption == "reason":
            await connection.execute("UPDATE commercial_order_closures SET reason='invalid'")
        elif corruption == "actor":
            await connection.execute("UPDATE commercial_order_closures SET actor_id=100")
        elif corruption == "proof_hash":
            await connection.execute(
                "UPDATE platega_reconciliation_reads SET evidence_hash=? WHERE id=?",
                ("f" * 64, proof_id),
            )
        else:
            async with connection.execute(
                "SELECT evidence_json FROM platega_reconciliation_reads WHERE id=?", (proof_id,)
            ) as cursor:
                evidence = json.loads((await cursor.fetchone())[0])
            evidence["provider_status" if corruption == "proof_status" else "payload"] = (
                "PENDING" if corruption == "proof_status" else "order:" + "f" * 32
            )
            encoded = json.dumps(evidence, separators=(",", ":"))
            fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
            await connection.execute(
                "UPDATE platega_reconciliation_reads SET evidence_json=?,evidence_hash=? "
                "WHERE id=?",
                (encoded, fingerprint, proof_id),
            )
        await connection.commit()
    repository = FinancialOrders(issuance.orders.database)
    with pytest.raises(StoredDataError, match="Stored.*closure"):
        await repository.get(issuance.order.id, issuance.orders.customer)


async def test_obligation_time_must_match_the_immutable_receipt(issuance):
    context = await canceled(issuance)
    await late_payment(issuance, context)
    async with issuance.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER paid_obligation_no_update")
        await connection.execute("UPDATE paid_order_obligations SET created_at=created_at+1")
    repository = FinancialOrders(issuance.orders.database)
    with pytest.raises(StoredDataError, match="obligation differs"):
        await repository.get(issuance.order.id, issuance.orders.customer)
