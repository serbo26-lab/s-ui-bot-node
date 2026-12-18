"""Native SQL protects frozen request values, ownership and recorded results."""

import asyncio
import json
from dataclasses import replace
from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.integrations.platega.models import Transaction
from sui_bot.orders.models import Charge
from sui_bot.payments.issuance.models import (
    CreationPhase,
    InvoiceConflict,
    InvoiceUnavailable,
    Uncertainty,
)
from sui_bot.payments.issuance.repository import InvoiceIntents
from sui_bot.storage import migrations
from sui_bot.users.models import TelegramIdentity
from tests.invoice_fixtures import CHECKOUT, PARAMETERS, count, get, issue, result
from tests.invoice_fixtures import issuance as issuance
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_catalog_drafts import NOW
from tests.test_orders import order_setup, reserve, snapshot
from tests.test_orders import orders as orders
from tests.test_payment_evidence import MERCHANT, OTHER, TRANSACTION, Reader


async def test_prepared_request_uses_existing_customer_and_purchased_snapshot(issuance):
    value = issuance.prepared
    assert value.phase == CreationPhase.PREPARED
    assert value.request.telegram_id == 100
    assert value.request.amount_minor == 9000
    assert value.request.payload == "order:" + issuance.order.id
    assert value.content == value.request.content()
    assert value.invoice is None
    assert value.started_at is None
    assert value.completed_at is None
    assert await count(issuance, "payment_references") == 0
    assert await count(issuance, "commercial_order_holds") == 1


async def test_parallel_preparation_is_one_intent_and_preserves_its_original_time(issuance):
    values = await asyncio.gather(
        *(
            issuance.intents.prepare(
                issuance.order.id, issuance.orders.customer, PARAMETERS, now=NOW + timedelta(days=1)
            )
            for _ in range(6)
        )
    )
    assert all(value == issuance.prepared for value in values)
    assert await count(issuance, "invoice_creation_intents") == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("merchant_id", OTHER),
        ("description", "Different copy"),
        ("return_url", "https://bot.example.test/another"),
        ("failed_url", "https://bot.example.test/different"),
    ],
)
async def test_prepared_request_cannot_be_rebuilt_with_changed_values(issuance, field, value):
    changed = replace(PARAMETERS, **{field: value})
    with pytest.raises(InvoiceConflict):
        await issuance.intents.prepare(
            issuance.order.id, issuance.orders.customer, changed, now=NOW
        )
    assert await get(issuance) == issuance.prepared


async def test_free_orders_do_not_prepare_a_provider_invoice(orders):
    purchased = snapshot().model_copy(
        update={"charge": Charge(base_minor=10000, discount_minor=10000)}
    )
    order = await reserve(orders, purchased=purchased)
    intents = InvoiceIntents(orders.database)
    with pytest.raises(InvoiceUnavailable):
        await intents.prepare(order.id, orders.customer, PARAMETERS, now=NOW)


async def test_unknown_attempt_cannot_be_completed_by_blindly_supplying_a_uuid(issuance):
    await issuance.intents.claim(issuance.order.id, issuance.orders.customer, now=NOW)
    await issuance.intents.unknown(
        issuance.order.id, issuance.orders.customer, Uncertainty.PROVIDER
    )
    invoice = result()
    with pytest.raises(InvoiceUnavailable):
        await issuance.intents.complete(
            issuance.order.id, issuance.orders.customer, invoice, now=NOW
        )
    assert await count(issuance, "payment_references") == 0


async def test_prepared_attempt_cannot_record_a_result_without_a_durable_claim(issuance):
    invoice = result()
    with pytest.raises(InvoiceUnavailable):
        await issuance.intents.complete(
            issuance.order.id, issuance.orders.customer, invoice, now=NOW
        )


async def test_exact_result_replay_retains_time_and_different_identity_conflicts(issuance):
    invoice = await issue(issuance)
    saved = await get(issuance)
    repeated = await issuance.intents.complete(
        issuance.order.id, issuance.orders.customer, invoice, now=NOW + timedelta(days=1)
    )
    assert repeated == saved
    different = result(transaction_id=OTHER)
    with pytest.raises(InvoiceConflict):
        await issuance.intents.complete(
            issuance.order.id, issuance.orders.customer, different, now=NOW
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("request_json", "{}"),
        ("request_content", b"{}"),
        ("request_hash", "a" * 64),
        ("prepared_at", 0),
    ],
)
async def test_sql_cannot_overwrite_the_frozen_request(issuance, field, value):
    sql = f"UPDATE invoice_creation_intents SET {field}=?"
    async with issuance.orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute(sql, (value,))
    assert await get(issuance) == issuance.prepared


async def test_sql_cannot_reopen_or_delete_a_claimed_attempt(issuance):
    await issuance.intents.claim(issuance.order.id, issuance.orders.customer, now=NOW)
    async with issuance.orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute(
                "UPDATE invoice_creation_intents SET phase='prepared',started_at=NULL"
            )
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute("DELETE FROM invoice_creation_intents")
    assert (await get(issuance)).phase == CreationPhase.REQUESTED


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("request_hash", "a" * 64, "integrity"),
        ("request_content", b"{}", "wire content"),
    ],
)
async def test_corrupted_request_is_detected_before_an_external_send(
    issuance, field, value, reason
):
    sql = f"UPDATE invoice_creation_intents SET {field}=?"
    async with issuance.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER invoice_intent_request_immutable")
        await connection.execute("DROP TRIGGER invoice_intent_phase_guard")
        await connection.execute(sql, (value,))
    with pytest.raises(RuntimeError, match=reason):
        await issue(issuance)
    assert issuance.creator.calls == []


async def test_request_body_does_not_rebuild_from_later_username_or_catalog_changes(issuance):
    identity = TelegramIdentity(telegram_id=100, username="ChangedExample", first_name="Changed")
    await issuance.orders.customers.observe(identity, NOW + timedelta(seconds=1))
    await issuance.orders.drafts.edit_metadata(
        "example",
        issuance.order.snapshot.metadata,
        expected_revision=2,
        now=NOW + timedelta(seconds=1),
    )
    await issue(issuance)
    request, content = issuance.creator.calls[0]
    assert content == issuance.prepared.content
    assert json.loads(content)["metadata"]["user_email"] == "100@telegram.org"
    assert request.amount_minor == 9000


async def test_private_identity_and_urls_do_not_appear_in_intent_representations(issuance):
    await issue(issuance)
    for model in (PARAMETERS, issuance.prepared, await get(issuance)):
        for value in (MERCHANT, TRANSACTION, CHECKOUT, issuance.order.id, issuance.orders.customer):
            assert value not in repr(model)


async def test_schema_27_upgrade_retains_preexisting_verified_money(tmp_path, monkeypatch):
    with monkeypatch.context() as predecessor:
        predecessor.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:27])
        old = await order_setup(tmp_path / "predecessor.sqlite")
    order = await reserve(old)
    payments = PaymentEvidenceLedger(old.database)
    reference = await payments.register(order.id, old.customer, TRANSACTION, MERCHANT, now=NOW)
    observed = Transaction(
        id=reference.expected.transaction_id,
        merchant_id=reference.expected.merchant_id,
        payload=reference.expected.payload,
        status="CONFIRMED",
        currency="RUB",
        amount="90",
    )
    paid = await payments.verify(order.id, old.customer, Reader(observed), now=NOW)
    await migrations.migrate(old.database)
    assert await payments.receipt(order.id, old.customer) == paid
    assert await old.ledger.active(old.customer) == order
    intents = InvoiceIntents(old.database)
    with pytest.raises(InvoiceConflict):
        await intents.prepare(order.id, old.customer, PARAMETERS, now=NOW)
    async with old.database.connect() as connection:
        async with connection.execute("PRAGMA integrity_check") as cursor:
            assert (await cursor.fetchone())[0] == "ok"
        async with connection.execute("PRAGMA foreign_key_check") as cursor:
            assert await cursor.fetchall() == []


async def test_sql_rejects_an_invoice_pointing_to_another_orders_transaction(issuance):
    another = await reserve(issuance.orders, customer=issuance.orders.other, request="b" * 32)
    await issuance.payments.register(another.id, issuance.orders.other, OTHER, MERCHANT, now=NOW)
    await issuance.intents.claim(issuance.order.id, issuance.orders.customer, now=NOW)
    async with issuance.orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError, match="FOREIGN KEY"):
            await connection.execute(
                "UPDATE invoice_creation_intents SET phase='issued',transaction_id=?,"
                "checkout_url=?,"
                "provider_status='PENDING',expires_in_seconds=900,completed_at=started_at",
                (OTHER, CHECKOUT),
            )
    assert (await get(issuance)).phase == CreationPhase.REQUESTED


async def test_sql_cannot_replace_the_original_claim_time(issuance):
    await issuance.intents.claim(issuance.order.id, issuance.orders.customer, now=NOW)
    async with issuance.orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute(
                "UPDATE invoice_creation_intents SET phase='unknown',uncertainty='provider_error',"
                "started_at=started_at+1"
            )
    assert (await get(issuance)).phase == CreationPhase.REQUESTED


@pytest.mark.parametrize(
    "field,value",
    [
        ("request_json", "{}"),
        ("request_content", b"{}"),
        ("request_hash", "a" * 64),
        ("prepared_at", 0),
    ],
)
async def test_even_a_valid_claim_cannot_change_the_frozen_request(issuance, field, value):
    sql = f"UPDATE invoice_creation_intents SET phase='requested',started_at=prepared_at,{field}=?"
    async with issuance.orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError, match="immutable"):
            await connection.execute(sql, (value,))
    assert await get(issuance) == issuance.prepared
