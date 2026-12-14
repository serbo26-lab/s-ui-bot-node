"""One native SQL snapshot combines creation and money without inferring application."""

import hashlib
import json

import pytest

from sui_bot.orders import store as orders_store
from sui_bot.orders.models import Charge, OrderUnavailable
from sui_bot.payments.issuance.models import CreationPhase
from sui_bot.payments.reading.models import PaymentKnowledge
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.storage.database import Database
from tests.invoice_fixtures import get, issue
from tests.invoice_fixtures import issuance as issuance
from tests.recovery_fixtures import claim, observation, recover
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_orders import reserve, snapshot
from tests.test_payment_evidence import OTHER, TRANSACTION, Reader


async def read(issuance):
    return await FinancialOrders(issuance.orders.database).get(
        issuance.order.id, issuance.orders.customer
    )


async def test_reserved_order_has_no_attempt_or_money_and_reuses_active_owner_lookup(orders):
    selected = await reserve(orders)
    repository = FinancialOrders(orders.database)
    result = await repository.get(selected.id, orders.customer)
    assert result.order == selected
    assert result.knowledge == PaymentKnowledge.NOT_REQUESTED
    assert result.held
    assert result.creation is result.reference is result.receipt is result.last_recovery is None
    assert await repository.active(orders.customer) == result
    assert await repository.active(orders.other) is None


async def test_prepared_intent_is_not_claimed_or_sent_by_reading(issuance):
    original = await get(issuance)
    result = await read(issuance)
    assert result.creation == original
    assert result.creation.phase == CreationPhase.PREPARED
    assert result.knowledge == PaymentKnowledge.NOT_REQUESTED
    assert result.receipt is result.reference is None
    assert issuance.creator.calls == []
    assert await get(issuance) == original


@pytest.mark.parametrize("unknown", [False, True])
async def test_attempt_without_a_reference_is_explicitly_unknown(issuance, unknown):
    await claim(issuance, unknown=unknown)
    result = await read(issuance)
    assert result.knowledge == PaymentKnowledge.OUTCOME_UNKNOWN
    assert result.creation.invoice is None
    assert result.reference is result.receipt is result.last_recovery is None
    assert result.held


async def test_recorded_creation_retains_the_original_checkout_without_claiming_paid_money(
    issuance,
):
    original = await issue(issuance)
    result = await read(issuance)
    assert result.knowledge == PaymentKnowledge.TRANSACTION_KNOWN
    assert result.creation.invoice == original
    assert result.reference.expected.transaction_id == original.transaction_id
    assert result.last_recovery is result.receipt is None


@pytest.mark.parametrize("status", ["PENDING", "FAILED", "UNKNOWN"])
async def test_recovered_reference_does_not_invent_a_checkout_or_release_the_hold(issuance, status):
    await claim(issuance)
    recovered = await recover(issuance, reader=Reader(observation(issuance, status=status)))
    result = await read(issuance)
    assert result.knowledge == PaymentKnowledge.TRANSACTION_KNOWN
    assert result.creation.phase == CreationPhase.REQUESTED
    assert result.creation.invoice is None
    assert result.reference == recovered.reference
    assert result.last_recovery == recovered.observation
    assert result.receipt is None
    assert result.held


async def test_verified_money_takes_precedence_over_creation_phase_and_later_dispute(issuance):
    await claim(issuance, unknown=True)
    original = await recover(issuance)
    later = await recover(issuance, reader=Reader(observation(issuance, status="DISPUTED")))
    restarted = FinancialOrders(Database(issuance.orders.database.path))
    result = await restarted.get(issuance.order.id, issuance.orders.customer)
    assert result.knowledge == PaymentKnowledge.MONEY_VERIFIED
    assert result.receipt == original.receipt
    assert result.last_recovery == later.observation
    assert result.last_recovery.evidence.provider_status == "DISPUTED"
    assert result.creation.phase == CreationPhase.UNKNOWN
    assert result.creation.invoice is None
    assert result.held
    # All private values are omitted from the aggregate representation.
    assert issuance.order.id not in repr(result)
    assert TRANSACTION not in repr(result)


async def test_ordinary_verification_without_recovery_uses_the_same_money_read_model(issuance):
    await issue(issuance)
    paid = await issuance.payments.verify(
        issuance.order.id, issuance.orders.customer, Reader(observation(issuance)), now=NOW
    )
    result = await read(issuance)
    assert result.knowledge == PaymentKnowledge.MONEY_VERIFIED
    assert result.receipt == paid
    assert result.last_recovery is None
    assert result.creation.invoice is not None


async def test_internal_reference_without_a_creation_intent_remains_readable(issuance):
    other = await reserve(issuance.orders, customer=issuance.orders.other, request="b" * 32)
    reference = await issuance.payments.register(
        other.id, issuance.orders.other, OTHER, issuance.prepared.request.merchant_id, now=NOW
    )
    result = await FinancialOrders(issuance.orders.database).get(other.id, issuance.orders.other)
    assert result.knowledge == PaymentKnowledge.TRANSACTION_KNOWN
    assert result.reference == reference
    assert result.creation is result.receipt is result.last_recovery is None


async def test_a_zero_charge_is_distinct_from_verified_money(orders):
    free = snapshot().model_copy(update={"charge": Charge(base_minor=10000, discount_minor=10000)})
    selected = await reserve(orders, purchased=free)
    result = await FinancialOrders(orders.database).get(selected.id, orders.customer)
    assert result.knowledge == PaymentKnowledge.NO_CHARGE
    assert result.reference is result.receipt is None
    assert result.held


@pytest.mark.parametrize("paid", [False, True])
async def test_foreign_owner_cannot_read_the_order_attempt_reference_or_money(issuance, paid):
    if paid:
        await claim(issuance)
        await recover(issuance)
    repository = FinancialOrders(issuance.orders.database)
    with pytest.raises(OrderUnavailable):
        await repository.get(issuance.order.id, issuance.orders.other)
    assert await repository.active(issuance.orders.other) is None


async def test_a_concurrent_writer_cannot_mix_old_attempt_and_new_money_in_one_read(
    issuance, monkeypatch
):
    await claim(issuance)
    original = orders_store.get

    async def interleave(*args):
        selected = await original(*args)
        await recover(issuance)
        return selected

    with monkeypatch.context() as concurrent:
        concurrent.setattr(orders_store, "get", interleave)
        before = await read(issuance)
    assert before.knowledge == PaymentKnowledge.OUTCOME_UNKNOWN
    assert before.reference is before.receipt is before.last_recovery is None
    after = await read(issuance)
    assert after.knowledge == PaymentKnowledge.MONEY_VERIFIED
    assert after.reference is not None
    assert after.receipt is not None


async def test_no_hold_does_not_imply_terminal_unpaid_or_applied_access(issuance):
    await claim(issuance)
    await recover(issuance)
    # Simulate a future durable close/apply transition; the read itself never releases holds.
    async with issuance.orders.database.transaction() as connection:
        await connection.execute("DELETE FROM commercial_order_holds")
    result = await read(issuance)
    assert not result.held
    assert result.knowledge == PaymentKnowledge.MONEY_VERIFIED
    assert result.creation.phase == CreationPhase.REQUESTED


@pytest.mark.parametrize("field,value", [("merchant_id", OTHER), ("order_amount_minor", 1)])
async def test_a_rehashed_but_mismatched_observation_cannot_become_displayed_financial_truth(
    issuance, field, value
):
    await claim(issuance)
    await recover(issuance)
    async with issuance.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER payment_recovery_no_update")
        async with connection.execute(
            "SELECT evidence_json FROM payment_recovery_observations"
        ) as cursor:
            encoded = (await cursor.fetchone())[0]
        data = json.loads(encoded)
        data[field] = value
        encoded = json.dumps(data)
        fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
        await connection.execute(
            "UPDATE payment_recovery_observations SET evidence_json=?,evidence_hash=?",
            (encoded, fingerprint),
        )
    with pytest.raises(RuntimeError, match="Stored recovery observation differs"):
        await read(issuance)


async def test_creation_and_reference_must_share_the_same_frozen_merchant(issuance):
    await issue(issuance)
    async with issuance.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER payment_references_no_update")
        await connection.execute("UPDATE payment_references SET merchant_id=?", (OTHER,))
    with pytest.raises(RuntimeError, match="Stored invoice request differs"):
        await read(issuance)
