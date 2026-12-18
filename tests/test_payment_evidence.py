"""Real SQL keeps money, invoice identity and purchased terms through replay and failure."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID

import aiosqlite
import pytest

from sui_bot.features.models import Feature
from sui_bot.integrations.platega.errors import PaymentConflict, PlategaError
from sui_bot.integrations.platega.models import Transaction
from sui_bot.orders.codec import encode
from sui_bot.orders.models import Charge
from sui_bot.payments.models import PaymentReferenceConflict, PaymentUnavailable
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_catalog_drafts import NOW
from tests.test_orders import order_setup, reserve, snapshot
from tests.test_orders import orders as orders

TRANSACTION = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee1"
MERCHANT = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee2"
OTHER = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee3"


@pytest.fixture
async def journal(orders):
    order = await reserve(orders)
    ledger = PaymentEvidenceLedger(orders.database)
    reference = await ledger.register(order.id, orders.customer, TRANSACTION, MERCHANT, now=NOW)
    return SimpleNamespace(orders=orders, order=order, ledger=ledger, reference=reference)


async def seed_schema26_order(orders):
    # Seed historical schema26 directly; the current admission service requires money storage.
    purchased = snapshot()
    encoded, fingerprint = encode(purchased)
    identifier = "a" * 32
    async with orders.database.transaction() as connection:
        await connection.execute(
            "INSERT INTO commercial_orders(id,customer_ref,request_key,kind,offer_key,period_key,"
            "snapshot_json,snapshot_hash,amount_minor,currency,scale,created_at) "
            "VALUES(?,?,?,'purchase','example','month',?,?,?,'RUB',2,?)",
            (
                identifier,
                orders.customer,
                identifier,
                encoded,
                fingerprint,
                purchased.charge.amount_minor,
                to_timestamp(NOW),
            ),
        )
        await connection.execute(
            "INSERT INTO commercial_order_holds(customer_ref,order_id) VALUES(?,?)",
            (orders.customer, identifier),
        )
    order = await orders.ledger.get(identifier, orders.customer)
    return order


class Reader:
    def __init__(self, value):
        self.value = value
        self.calls = []

    async def transaction(self, transaction_id):
        self.calls.append(transaction_id)
        return self.value


def observation(journal, **changes):
    expected = journal.reference.expected
    return Transaction(
        id=expected.transaction_id,
        merchant_id=expected.merchant_id,
        payload=expected.payload,
        status="CONFIRMED",
        currency="RUB",
        amount=str(Decimal(expected.amount_minor) / 100),
    ).model_copy(update=changes)


async def verify(journal, reader=None, now=NOW):
    return await journal.ledger.verify(
        journal.order.id, journal.orders.customer, reader or Reader(observation(journal)), now=now
    )


async def rows(journal, table):
    assert table in {"payment_references", "payment_receipts", "commercial_order_holds"}
    async with (
        journal.orders.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM " + table) as cursor,
    ):
        return (await cursor.fetchone())[0]


async def test_reference_uses_immutable_order_price_and_generated_order_payload(journal):
    reference = journal.reference
    assert reference.expected.amount_minor == journal.order.snapshot.charge.amount_minor == 9000
    assert reference.expected.payload == "order:" + journal.order.id
    assert reference.created_at == NOW
    assert await journal.ledger.receipt(journal.order.id, journal.orders.customer) is None
    assert await rows(journal, "commercial_order_holds") == 1


async def test_parallel_reference_replay_and_restart_keep_exact_identity(journal):
    replayed = await asyncio.gather(
        *(
            journal.ledger.register(
                journal.order.id,
                journal.orders.customer,
                TRANSACTION,
                MERCHANT,
                now=NOW + timedelta(days=1),
            )
            for _ in range(6)
        )
    )
    assert all(value == journal.reference for value in replayed)
    restarted = PaymentEvidenceLedger(Database(journal.orders.database.path))
    assert await restarted.reference(journal.order.id, journal.orders.customer) == journal.reference
    assert await rows(journal, "payment_references") == 1


@pytest.mark.parametrize("transaction,merchant", [(OTHER, MERCHANT), (TRANSACTION, OTHER)])
async def test_recovery_cannot_overwrite_real_provider_identity(journal, transaction, merchant):
    with pytest.raises(PaymentReferenceConflict):
        await journal.ledger.register(
            journal.order.id, journal.orders.customer, transaction, merchant, now=NOW
        )
    assert (
        await journal.ledger.reference(journal.order.id, journal.orders.customer)
        == journal.reference
    )


async def test_transaction_identity_cannot_fund_two_orders_or_customers(journal):
    another = await reserve(journal.orders, customer=journal.orders.other, request="b" * 32)
    with pytest.raises(PaymentReferenceConflict):
        await journal.ledger.register(
            another.id, journal.orders.other, TRANSACTION, MERCHANT, now=NOW
        )
    assert await rows(journal, "payment_references") == 1
    assert await rows(journal, "payment_receipts") == 0


async def test_foreign_owner_cannot_read_or_reconcile_or_bind_the_payment(journal):
    reader = Reader(observation(journal))
    with pytest.raises(PaymentUnavailable):
        await journal.ledger.reference(journal.order.id, journal.orders.other)
    with pytest.raises(PaymentUnavailable):
        await journal.ledger.receipt(journal.order.id, journal.orders.other)
    with pytest.raises(PaymentUnavailable):
        await journal.ledger.verify(journal.order.id, journal.orders.other, reader, now=NOW)
    with pytest.raises(PaymentUnavailable):
        await journal.ledger.register(
            journal.order.id, journal.orders.other, OTHER, MERCHANT, now=NOW
        )
    assert reader.calls == []


async def test_free_orders_do_not_create_provider_payments(orders):
    purchased = snapshot().model_copy(
        update={"charge": Charge(base_minor=10000, discount_minor=10000)}
    )
    order = await reserve(orders, purchased=purchased)
    ledger = PaymentEvidenceLedger(orders.database)
    with pytest.raises(PaymentUnavailable):
        await ledger.register(order.id, orders.customer, TRANSACTION, MERCHANT, now=NOW)


async def test_parallel_confirmations_write_one_receipt_and_keep_hold(journal):
    results = await asyncio.gather(*(verify(journal) for _ in range(6)))
    assert all(value == results[0] for value in results)
    assert await rows(journal, "payment_receipts") == 1
    assert await rows(journal, "commercial_order_holds") == 1
    assert results[0].evidence.order_amount_minor == 9000


async def test_receipt_replay_preserves_original_verification_time_across_restart(journal):
    original = await verify(journal)
    repeated = await verify(journal, now=NOW + timedelta(days=3))
    restarted = PaymentEvidenceLedger(Database(journal.orders.database.path))
    assert repeated == original
    assert await restarted.receipt(journal.order.id, journal.orders.customer) == original


async def test_current_sale_disable_does_not_discard_issued_invoice_or_confirmed_money(journal):
    policy = await journal.orders.policy.get()
    await journal.orders.policy.configure(Feature.CATALOG, False, expected_revision=policy.revision)
    replayed = await journal.ledger.register(
        journal.order.id, journal.orders.customer, TRANSACTION, MERCHANT, now=NOW
    )
    paid = await verify(journal, now=NOW + timedelta(days=10))
    assert replayed == journal.reference
    assert paid.evidence.order_amount_minor == 9000
    assert paid.verified_at == NOW + timedelta(days=10)


async def test_customer_fee_and_rounding_are_durable_separate_financial_facts(journal):
    reader = Reader(
        observation(
            journal,
            amount=Decimal(102),
            commission=Decimal("11.25"),
            commission_type=0,
            payment_method="SBPQR",
            paid_amount=Decimal(102),
            pending_amount=Decimal(0),
        )
    )
    saved = await verify(journal, reader)
    assert saved.evidence.order_amount_minor == 9000
    assert saved.evidence.received_amount_minor == 10200
    assert saved.evidence.customer_fee_minor == 1125
    assert saved.evidence.rounding_minor == 75
    assert await journal.ledger.receipt(journal.order.id, journal.orders.customer) == saved


@pytest.mark.parametrize("status", ["PENDING", "UNKNOWN", "CANCELED", "FAILED", "EXPIRED"])
async def test_non_confirmation_cannot_write_money_or_release_the_order_hold(journal, status):
    reader = Reader(observation(journal, status=status))
    with pytest.raises(PaymentConflict, match="status"):
        await verify(journal, reader)
    assert await rows(journal, "payment_receipts") == 0
    assert await rows(journal, "commercial_order_holds") == 1


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"id": UUID(OTHER)}, "transaction"),
        ({"merchant_id": UUID(OTHER)}, "merchant"),
        ({"payload": "order:another"}, "payload"),
        ({"currency": "USD"}, "currency"),
        ({"amount": Decimal("89.99")}, "amount"),
    ],
)
async def test_wrong_confirmed_evidence_never_records_a_receipt(journal, change, reason):
    reader = Reader(observation(journal, **change))
    with pytest.raises(PaymentConflict, match=reason):
        await verify(journal, reader)
    assert await rows(journal, "payment_receipts") == 0


async def test_later_dispute_does_not_delete_the_original_verified_money(journal):
    saved = await verify(journal)
    reader = Reader(observation(journal, status="DISPUTED"))
    with pytest.raises(PaymentConflict, match="status"):
        await verify(journal, reader)
    assert await journal.ledger.receipt(journal.order.id, journal.orders.customer) == saved


async def test_changed_fee_evidence_does_not_silently_replace_a_previous_receipt(journal):
    saved = await verify(journal)
    reader = Reader(
        observation(journal, amount=Decimal(101), commission=Decimal(11), commission_type=0)
    )
    with pytest.raises(PaymentReferenceConflict):
        await verify(journal, reader)
    assert await journal.ledger.receipt(journal.order.id, journal.orders.customer) == saved


async def test_provider_read_does_not_hold_a_sql_write_transaction(journal):
    class IndependentWriter(Reader):
        async def transaction(self, transaction_id):
            async with journal.orders.database.transaction() as connection:
                await connection.execute(
                    "UPDATE customers SET first_name='Writer' WHERE telegram_id=100"
                )
            return await super().transaction(transaction_id)

    reader = IndependentWriter(observation(journal))
    async with asyncio.timeout(2):
        saved = await verify(journal, reader)
    assert saved.evidence.order_amount_minor == 9000


@pytest.mark.parametrize("failure", [PlategaError("transport_error"), asyncio.CancelledError()])
async def test_unknown_provider_result_or_cancellation_preserves_unfinished_state(journal, failure):
    class FailedReader:
        async def transaction(self, transaction_id):
            raise failure

    reader = FailedReader()
    with pytest.raises(type(failure)):
        await verify(journal, reader)
    assert await rows(journal, "payment_receipts") == 0
    assert await rows(journal, "commercial_order_holds") == 1


async def test_failed_receipt_insert_rolls_back_and_later_verification_can_finish(journal):
    async with journal.orders.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_test_receipt BEFORE INSERT ON payment_receipts "
            "BEGIN SELECT RAISE(ABORT,'Synthetic failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError, match="Synthetic failure"):
        await verify(journal)
    assert await rows(journal, "payment_receipts") == 0
    async with journal.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER reject_test_receipt")
    saved = await verify(journal)
    assert saved.evidence.order_amount_minor == 9000


@pytest.mark.parametrize("table", ["payment_references", "payment_receipts"])
@pytest.mark.parametrize("action", ["UPDATE", "DELETE"])
async def test_sql_cannot_overwrite_or_delete_invoice_identity_or_money(journal, table, action):
    saved = await verify(journal)
    sql = f"UPDATE {table} SET order_id=order_id" if action == "UPDATE" else f"DELETE FROM {table}"
    async with journal.orders.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute(sql)
    assert await journal.ledger.receipt(journal.order.id, journal.orders.customer) == saved


async def test_no_sensitive_reference_is_visible_in_receipt_representations(journal):
    saved = await verify(journal)
    for model in (journal.reference, saved):
        for value in (TRANSACTION, MERCHANT, journal.order.id, journal.orders.customer):
            assert value not in repr(model)


async def test_unknown_order_cannot_bind_a_provider_transaction(orders):
    ledger = PaymentEvidenceLedger(orders.database)
    with pytest.raises(PaymentUnavailable):
        await ledger.register("c" * 32, orders.customer, TRANSACTION, MERCHANT, now=NOW)


async def test_naive_verification_time_rolls_back_the_receipt(journal):
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError, match="timezone"):
        await verify(journal, now=naive)
    assert await rows(journal, "payment_receipts") == 0


async def test_corrupted_order_columns_cannot_be_used_as_new_expected_money(journal):
    async with journal.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER commercial_orders_no_update")
        await connection.execute("UPDATE commercial_orders SET amount_minor=8000")
    with pytest.raises(RuntimeError, match="snapshot columns"):
        await journal.ledger.reference(journal.order.id, journal.orders.customer)


async def test_corrupted_receipt_columns_are_not_returned_as_verified_evidence(journal):
    await verify(journal)
    async with journal.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER payment_receipts_no_update")
        await connection.execute(
            "UPDATE payment_receipts SET order_amount_minor=8000,customer_fee_minor=1000"
        )
    with pytest.raises(RuntimeError, match="immutable order"):
        await journal.ledger.receipt(journal.order.id, journal.orders.customer)


async def test_schema_26_upgrade_preserves_orders_and_global_holds(tmp_path, monkeypatch):
    # Build the actual predecessor, including its original immutable order and hold.
    with monkeypatch.context() as predecessor:
        predecessor.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:26])
        orders = await order_setup(tmp_path / "predecessor.sqlite")
    order = await seed_schema26_order(orders)
    await migrations.migrate(orders.database)
    ledger = PaymentEvidenceLedger(orders.database)
    reference = await ledger.register(order.id, orders.customer, TRANSACTION, MERCHANT, now=NOW)
    assert reference.expected.amount_minor == order.snapshot.charge.amount_minor
    assert await orders.ledger.active(orders.customer) == order
    async with orders.database.connect() as connection:
        async with connection.execute("PRAGMA integrity_check") as cursor:
            assert (await cursor.fetchone())[0] == "ok"
        async with connection.execute("PRAGMA foreign_key_check") as cursor:
            assert await cursor.fetchall() == []
