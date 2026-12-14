"""SQL interruption, parallel first writes and immutable history use native connections."""

import asyncio
from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.payments import store as payments
from sui_bot.payments.models import PaymentReferenceConflict
from sui_bot.payments.recovery import store
from tests.invoice_fixtures import count
from tests.invoice_fixtures import issuance as issuance
from tests.recovery_fixtures import claim, observation, observations, recover
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_payment_evidence import Reader


async def test_parallel_first_recoveries_share_one_durable_observation_and_money(issuance):
    await claim(issuance)
    results = await asyncio.gather(
        *(recover(issuance, now=NOW + timedelta(seconds=index)) for index in range(6))
    )
    assert all(value == results[0] for value in results)
    assert len(await observations(issuance)) == 1
    assert await count(issuance, "payment_references") == 1
    assert await count(issuance, "payment_receipts") == 1


@pytest.mark.parametrize("existing", [False, True])
async def test_failure_after_all_financial_inserts_rolls_back_the_whole_transaction(
    issuance, monkeypatch, existing
):
    await claim(issuance)
    if existing:
        await recover(issuance, reader=Reader(observation(issuance, status="PENDING")))
    before = await observations(issuance)
    original = payments.record

    async def fail_after_record(*args, **kwargs):
        await original(*args, **kwargs)
        raise aiosqlite.OperationalError("synthetic commit interruption")

    with monkeypatch.context() as failed:
        failed.setattr(payments, "record", fail_after_record)
        with pytest.raises(aiosqlite.OperationalError, match="synthetic commit interruption"):
            await recover(issuance)
    assert await observations(issuance) == before
    assert await count(issuance, "payment_references") == int(existing)
    assert await count(issuance, "payment_receipts") == 0
    assert await count(issuance, "commercial_order_holds") == 1
    assert (await recover(issuance)).receipt is not None


@pytest.mark.parametrize("mutation", ["update", "delete"])
async def test_recovery_history_cannot_be_rewritten_or_removed(issuance, mutation):
    await claim(issuance)
    await recover(issuance)
    before = await observations(issuance)
    statement = (
        "UPDATE payment_recovery_observations SET actor_id=400"
        if mutation == "update"
        else "DELETE FROM payment_recovery_observations"
    )
    async with issuance.orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute(statement)
    assert await observations(issuance) == before


@pytest.mark.parametrize("corruption", ["hash", "transaction"])
async def test_read_decoder_rejects_corrupted_recovery_evidence(issuance, corruption):
    await claim(issuance)
    await recover(issuance)
    row = (await observations(issuance))[0]
    if corruption == "hash":
        row["evidence_hash"] = "f" * 64
    else:
        row["transaction_id"] = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee3"
    with pytest.raises(RuntimeError, match="Stored recovery observation"):
        store.decode(row)


async def test_corrupted_frozen_request_is_rejected_before_provider_io(issuance):
    await claim(issuance)
    async with issuance.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER invoice_intent_request_immutable")
        await connection.execute("DROP TRIGGER invoice_intent_phase_guard")
        await connection.execute("UPDATE invoice_creation_intents SET request_hash=?", ("f" * 64,))
    reader = Reader(observation(issuance))
    with pytest.raises(RuntimeError, match="Stored invoice request integrity"):
        await recover(issuance, reader=reader)
    assert reader.calls == []
    assert await count(issuance, "payment_references") == 0


async def test_unchanged_confirmed_identity_with_different_money_cannot_rewrite_receipt(issuance):
    await claim(issuance)
    original = await recover(issuance)
    before = await observations(issuance)
    # A different valid buyer-fee observation is not the original immutable money receipt.
    changed = observation(issuance, amount="101", commission="11", commission_type=0)
    with pytest.raises(PaymentReferenceConflict):
        await recover(issuance, reader=Reader(changed))
    assert await observations(issuance) == before
    assert (
        await issuance.payments.receipt(issuance.order.id, issuance.orders.customer)
        == original.receipt
    )
