"""Native SQL recovery proves correlation, replay and conservative financial boundaries."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from sui_bot.features.models import Feature
from sui_bot.integrations.platega.errors import PaymentConflict, PlategaError
from sui_bot.integrations.platega.models import VerifiedPayment
from sui_bot.payments.issuance.models import CreationPhase, CreationUncertain
from sui_bot.payments.models import PaymentReferenceConflict
from sui_bot.payments.recovery.models import RecoveryUnavailable
from sui_bot.payments.recovery.service import PaymentRecovery
from sui_bot.storage.database import Database
from tests.invoice_fixtures import count, get, issue
from tests.invoice_fixtures import issuance as issuance
from tests.recovery_fixtures import ACTOR, claim, observation, observations, recover
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_orders import reserve
from tests.test_payment_evidence import OTHER, TRANSACTION, Reader


@pytest.mark.parametrize("unknown", [False, True])
async def test_claimed_attempt_recovers_confirmed_money_without_fabricating_checkout(
    issuance, unknown
):
    await claim(issuance, unknown=unknown)
    original = await get(issuance)
    reader = Reader(observation(issuance))
    result = await recover(issuance, reader=reader)
    assert reader.calls == [UUID(TRANSACTION)]
    assert result.receipt.evidence.order_amount_minor == 9000
    assert result.receipt == await issuance.payments.receipt(
        issuance.order.id, issuance.orders.customer
    )
    assert not isinstance(result.observation.evidence, VerifiedPayment)
    assert result.observation.actor_id == ACTOR
    assert result.observation.observed_at == NOW
    assert result.observation.evidence.provider_status == "CONFIRMED"
    assert await get(issuance) == original
    assert original.invoice is None
    with pytest.raises(CreationUncertain):
        await issue(issuance)
    assert issuance.creator.calls == []
    assert await count(issuance, "commercial_order_holds") == 1


@pytest.mark.parametrize("status", ["PENDING", "FAILED", "CANCELED", "EXPIRED", "UNKNOWN"])
async def test_non_confirmed_recovery_records_identity_but_never_money_or_releases_hold(
    issuance, status
):
    await claim(issuance)
    result = await recover(issuance, reader=Reader(observation(issuance, status=status)))
    assert result.receipt is None
    assert result.observation.evidence.provider_status == status
    assert await count(issuance, "payment_references") == 1
    assert await count(issuance, "payment_receipts") == 0
    assert await count(issuance, "commercial_order_holds") == 1
    assert (await get(issuance)).phase == CreationPhase.REQUESTED


async def test_pending_then_paid_then_dispute_retains_paid_fact_and_all_observations(issuance):
    await claim(issuance)
    pending = await recover(issuance, reader=Reader(observation(issuance, status="PENDING")))
    paid = await recover(issuance, now=NOW + timedelta(minutes=1))
    disputed = await recover(
        issuance,
        reader=Reader(observation(issuance, status="DISPUTED")),
        now=NOW + timedelta(minutes=2),
    )
    assert pending.receipt is None
    assert paid.receipt == disputed.receipt
    assert pending.reference == paid.reference == disputed.reference
    assert len(await observations(issuance)) == 3
    assert await count(issuance, "payment_receipts") == 1
    assert await count(issuance, "commercial_order_holds") == 1


async def test_identical_parallel_recovery_and_restart_replay_original_actor_and_time(issuance):
    await claim(issuance)
    first = await recover(issuance)
    service = PaymentRecovery(
        Database(issuance.orders.database.path), lambda actor: actor in (300, 400)
    )
    repeats = await asyncio.gather(
        *(
            recover(issuance, service=service, actor_id=400, now=NOW + timedelta(days=1))
            for _ in range(5)
        )
    )
    assert all(value == first for value in repeats)
    assert len(await observations(issuance)) == 1
    assert await count(issuance, "payment_receipts") == 1


@pytest.mark.parametrize("actor", [0, -1, True, 100, 200, 400])
async def test_unauthorized_actor_cannot_read_provider_or_write_facts(issuance, actor):
    await claim(issuance)
    reader = Reader(observation(issuance))
    with pytest.raises((RecoveryUnavailable, ValueError)):
        await recover(issuance, actor_id=actor, reader=reader)
    assert reader.calls == []
    assert await observations(issuance) == []


async def test_authority_is_rechecked_after_provider_io(issuance):
    await claim(issuance)
    allowed = True

    class RevokingReader:
        async def transaction(self, transaction_id):
            nonlocal allowed
            allowed = False
            return observation(issuance)

    service = PaymentRecovery(issuance.orders.database, lambda actor: allowed)
    reader = RevokingReader()
    with pytest.raises(RecoveryUnavailable):
        await recover(issuance, service=service, reader=reader)
    assert await count(issuance, "payment_references") == 0
    assert await observations(issuance) == []


@pytest.mark.parametrize("source", ["prepared", "wrong_owner", "wrong_order"])
async def test_missing_or_unadmitted_owner_bound_attempt_is_rejected_before_provider(
    issuance, source
):
    if source != "prepared":
        await claim(issuance)
    changes = {"customer_ref": issuance.orders.other} if source == "wrong_owner" else {}
    if source == "wrong_order":
        changes["order_id"] = "b" * 32
    reader = Reader(observation(issuance))
    with pytest.raises(RecoveryUnavailable):
        await recover(issuance, reader=reader, **changes)
    assert reader.calls == []
    assert await count(issuance, "payment_references") == 0


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"id": UUID(OTHER)}, "transaction"),
        ({"merchant_id": UUID(OTHER)}, "merchant"),
        ({"payload": "order:another"}, "payload"),
        ({"currency": "USD"}, "currency"),
        ({"amount": Decimal("89.99")}, "amount"),
        ({"amount": Decimal("90.01")}, "amount"),
    ],
)
async def test_wrong_provider_identity_or_charge_cannot_bind_reference(issuance, changes, reason):
    await claim(issuance)
    with pytest.raises(PaymentConflict, match=reason):
        await recover(issuance, reader=Reader(observation(issuance, **changes)))
    assert await count(issuance, "payment_references") == 0
    assert await count(issuance, "payment_receipts") == 0
    assert await observations(issuance) == []


async def test_buyer_fee_is_verified_and_saved_separately_from_frozen_price(issuance):
    await claim(issuance)
    reader = Reader(
        observation(issuance, amount=Decimal("101"), commission=Decimal("11"), commission_type=0)
    )
    result = await recover(issuance, reader=reader)
    assert result.receipt.evidence.order_amount_minor == 9000
    assert result.receipt.evidence.received_amount_minor == 10100
    assert result.receipt.evidence.customer_fee_minor == 1100
    assert len(reader.calls) == 1


async def test_preexisting_issued_invoice_is_reconciled_without_replacing_url_or_id(issuance):
    await issue(issuance)
    original = await get(issuance)
    recovered = await recover(issuance)
    assert recovered.receipt is not None
    assert await get(issuance) == original
    reader = Reader(observation(issuance, id=UUID(OTHER)))
    with pytest.raises(PaymentReferenceConflict):
        await recover(issuance, transaction_id=OTHER, reader=reader)
    assert reader.calls == []
    assert await get(issuance) == original


async def test_two_parallel_real_transactions_cannot_both_bind_the_same_attempt(issuance):
    await claim(issuance)
    results = await asyncio.gather(
        recover(issuance),
        recover(
            issuance, transaction_id=OTHER, reader=Reader(observation(issuance, id=UUID(OTHER)))
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(value, PaymentReferenceConflict) for value in results) == 1
    assert len(await observations(issuance)) == 1
    assert await count(issuance, "payment_references") == 1
    assert await count(issuance, "payment_receipts") == 1


async def test_transaction_already_bound_to_another_order_is_not_reused(issuance):
    await claim(issuance)
    other = await reserve(issuance.orders, customer=issuance.orders.other, request="b" * 32)
    await issuance.payments.register(
        other.id, issuance.orders.other, TRANSACTION, issuance.prepared.request.merchant_id, now=NOW
    )
    with pytest.raises(PaymentReferenceConflict):
        await recover(issuance)
    assert await observations(issuance) == []
    assert await count(issuance, "payment_receipts") == 0


async def test_disabled_new_sales_does_not_suppress_already_paid_recovery(issuance):
    await claim(issuance)
    current = await issuance.orders.policy.get()
    await issuance.orders.policy.configure(
        Feature.CATALOG, False, expected_revision=current.revision
    )
    assert (await recover(issuance)).receipt is not None


@pytest.mark.parametrize("failure", ["provider", "cancel", "invalid_model"])
async def test_failed_or_cancelled_provider_read_never_mutates_financial_state(issuance, failure):
    await claim(issuance)

    class FailingReader:
        async def transaction(self, transaction_id):
            if failure == "provider":
                raise PlategaError("http")
            if failure == "cancel":
                raise asyncio.CancelledError()
            return observation(issuance, amount=True)

    reader = FailingReader()
    with pytest.raises((PlategaError, asyncio.CancelledError, ValidationError)):
        await recover(issuance, reader=reader)
    assert await count(issuance, "payment_references") == 0
    assert await count(issuance, "payment_receipts") == 0
    assert await observations(issuance) == []
