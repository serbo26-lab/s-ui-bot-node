"""One active creation gate and immutable purchased snapshots use real SQLite transactions."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import aiosqlite
import pytest
from pydantic import ValidationError

from sui_bot.catalog.models import OfferMetadata, PeriodTerms
from sui_bot.content.models import Entity, RichText
from sui_bot.features.models import Feature, FeatureUnavailable
from sui_bot.features.repository import FeatureRepository
from sui_bot.orders.models import (
    ActiveOrderConflict,
    Charge,
    OrderConflict,
    OrderDisabled,
    OrderKind,
    OrderSnapshot,
    OrderUnavailable,
)
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.support.catalog_ledger import CatalogDrafts
from tests.support.order_ledger import OrderLedger
from tests.test_catalog_drafts import NOW, TERMS


@pytest.fixture
async def orders(tmp_path):
    return await order_setup(tmp_path / "orders.sqlite")


async def order_setup(path):
    database = Database(path)
    await migrations.migrate(database)
    customers = CustomerRepository(database)
    one = await customers.observe(
        TelegramIdentity(telegram_id=100, username=None, first_name="One"), NOW
    )
    two = await customers.observe(
        TelegramIdentity(telegram_id=200, username=None, first_name="Two"), NOW
    )
    drafts = CatalogDrafts(database)
    for key in ("example", "another"):
        await drafts.create(key, OfferMetadata(title="Example offer"), now=NOW)
        await drafts.add_period(key, "month", TERMS, expected_revision=1, now=NOW)
    return SimpleNamespace(
        database=database,
        customers=customers,
        customer=one.reference,
        other=two.reference,
        ledger=OrderLedger(database),
        drafts=drafts,
        policy=FeatureRepository(database),
    )


def snapshot(kind=OrderKind.PURCHASE, *, offer="example", subscription="subscription-one"):
    return OrderSnapshot(
        kind=kind,
        offer_key=offer,
        offer_revision=2,
        period_key="month",
        period_revision=1,
        metadata=OfferMetadata(
            title="Purchased title", description=RichText("Native text", (Entity("bold", 0, 6),))
        ),
        terms=TERMS,
        charge=Charge(base_minor=10000, discount_minor=1000),
        panel_id="panel-one",
        profile_id="group-one",
        profile_revision=3,
        subscription_id=None if kind == OrderKind.PURCHASE else subscription,
        subscription_revision=None if kind == OrderKind.PURCHASE else 4,
    )


async def reserve(
    orders, *, kind=OrderKind.PURCHASE, request="a" * 32, customer=None, purchased=None
):
    return await orders.ledger.reserve(
        customer or orders.customer, request, purchased or snapshot(kind), now=NOW
    )


async def count(orders):
    async with (
        orders.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM commercial_orders") as cursor,
    ):
        return (await cursor.fetchone())[0]


async def test_order_retains_all_purchased_terms_native_entities_and_exact_integer_charge(orders):
    purchased = snapshot()
    saved = await reserve(orders, purchased=purchased)
    assert saved.snapshot == purchased
    assert saved.snapshot.charge.amount_minor == 9000
    assert saved.snapshot.terms.currency == "RUB"
    assert saved.snapshot.terms.scale == 2
    assert saved.created_at == NOW
    assert await orders.ledger.active(orders.customer) == saved
    assert await orders.ledger.get(saved.id, orders.customer) == saved
    assert orders.customer not in repr(saved)
    assert "subscription-one" not in repr(saved)


async def test_later_catalog_edit_does_not_change_the_order_or_its_period_snapshot(orders):
    saved = await reserve(orders)
    await orders.drafts.edit_period(
        "example",
        "month",
        PeriodTerms(days=365, price_minor=99999, quota_bytes=12345),
        expected_revision=2,
        now=NOW,
        enabled=False,
    )
    await orders.drafts.edit_metadata(
        "example",
        OfferMetadata(title="Changed later"),
        expected_revision=3,
        now=NOW,
    )
    assert await orders.ledger.get(saved.id, orders.customer) == saved
    assert saved.snapshot.terms == TERMS
    assert saved.snapshot.metadata.title == "Purchased title"


async def test_same_request_concurrently_returns_one_immutable_order_and_restart_replays(orders):
    outcomes = await asyncio.gather(*(reserve(orders) for _ in range(8)))
    assert len({item.id for item in outcomes}) == 1
    assert await count(orders) == 1
    restarted = OrderLedger(Database(orders.database.path))
    replay = await restarted.reserve(
        orders.customer, "a" * 32, snapshot(), now=NOW + timedelta(days=1)
    )
    assert replay == outcomes[0]


@pytest.mark.parametrize(
    "kinds",
    [
        (OrderKind.PURCHASE, OrderKind.RENEW),
        (OrderKind.RENEW, OrderKind.RENEW),
        (OrderKind.CHANGE, OrderKind.PURCHASE),
    ],
)
async def test_different_requests_share_one_global_gate_even_for_different_subscriptions(
    orders, kinds
):
    outcomes = await asyncio.gather(
        reserve(orders, kind=kinds[0]),
        reserve(
            orders,
            kind=kinds[1],
            request="b" * 32,
            purchased=snapshot(kinds[1], offer="another", subscription="subscription-two"),
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(item, ActiveOrderConflict) for item in outcomes) == 1
    assert sum(not isinstance(item, Exception) for item in outcomes) == 1
    assert await count(orders) == 1
    blocked = next(item for item in outcomes if isinstance(item, ActiveOrderConflict))
    assert blocked.order_id == (await orders.ledger.active(orders.customer)).id
    assert blocked.order_id not in str(blocked)


async def test_customer_gates_and_same_request_keys_are_independent(orders):
    one, two = await asyncio.gather(reserve(orders), reserve(orders, customer=orders.other))
    assert one.id != two.id
    assert await count(orders) == 2
    with pytest.raises(OrderUnavailable):
        await orders.ledger.get(one.id, orders.other)


async def test_changed_request_payload_conflicts_without_overwriting_saved_order(orders):
    original = await reserve(orders)
    changed = snapshot().model_copy(
        update={"charge": Charge(base_minor=10000, discount_minor=2000)}
    )
    with pytest.raises(OrderConflict):
        await reserve(orders, purchased=changed)
    assert await orders.ledger.get(original.id, orders.customer) == original
    assert await count(orders) == 1


@pytest.mark.parametrize(
    "kind,feature",
    [
        (OrderKind.PURCHASE, Feature.CATALOG),
        (OrderKind.RENEW, Feature.RENEW),
        (OrderKind.CHANGE, Feature.CHANGE),
    ],
)
async def test_current_action_flag_is_checked_in_the_creation_transaction(orders, kind, feature):
    policy = await orders.policy.get()
    await orders.policy.configure(feature, False, expected_revision=policy.revision)
    with pytest.raises(OrderDisabled):
        await reserve(orders, kind=kind)
    assert await count(orders) == 0
    assert await orders.ledger.active(orders.customer) is None


async def test_disabling_purchases_does_not_disable_renewal_or_modify_existing_order(orders):
    state = await orders.policy.get()
    await orders.policy.configure(Feature.CATALOG, False, expected_revision=state.revision)
    saved = await reserve(orders, kind=OrderKind.RENEW)
    state = await orders.policy.get()
    await orders.policy.configure(Feature.RENEW, False, expected_revision=state.revision)
    assert await reserve(orders, kind=OrderKind.RENEW) == saved
    assert await orders.ledger.get(saved.id, orders.customer) == saved


async def test_existing_request_replays_even_when_current_configuration_is_unavailable(orders):
    saved = await reserve(orders)
    async with orders.database.transaction() as connection:
        await connection.execute("DELETE FROM feature_flags WHERE key='catalog'")
    assert await reserve(orders) == saved
    with pytest.raises(FeatureUnavailable):
        await reserve(orders, customer=orders.other)
    assert await count(orders) == 1


async def test_sql_cannot_update_or_delete_immutable_order_values(orders):
    saved = await reserve(orders)
    for statement in (
        "UPDATE commercial_orders SET amount_minor=1 WHERE id=?",
        "UPDATE commercial_orders SET snapshot_json='{}' WHERE id=?",
        "DELETE FROM commercial_orders WHERE id=?",
    ):
        async with orders.database.transaction() as connection:
            with pytest.raises(aiosqlite.IntegrityError):
                await connection.execute(statement, (saved.id,))
    assert await orders.ledger.get(saved.id, orders.customer) == saved


async def test_used_period_and_customer_cannot_be_deleted(orders):
    await reserve(orders)
    for statement, args in (
        ("DELETE FROM catalog_periods WHERE offer_key=?", ("example",)),
        ("DELETE FROM customers WHERE customer_ref=?", (orders.customer,)),
    ):
        async with orders.database.transaction() as connection:
            with pytest.raises(aiosqlite.IntegrityError):
                await connection.execute(statement, args)


async def test_failure_after_order_insert_rolls_back_order_and_active_gate(orders):
    async with orders.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_hold BEFORE INSERT ON commercial_order_holds "
            "BEGIN SELECT RAISE(ABORT,'Synthetic hold failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError, match="Synthetic hold failure"):
        await reserve(orders)
    assert await count(orders) == 0
    assert await orders.ledger.active(orders.customer) is None


async def test_cancelled_transaction_does_not_reserve_or_leave_partial_snapshot(
    orders, monkeypatch
):
    from sui_bot.orders import repository

    original = repository.store.reserve

    async def cancel(*args, **kwargs):
        await original(*args, **kwargs)
        raise asyncio.CancelledError()

    monkeypatch.setattr(repository.store, "reserve", cancel)
    with pytest.raises(asyncio.CancelledError):
        await reserve(orders)
    assert await count(orders) == 0
    assert await orders.ledger.active(orders.customer) is None


async def test_snapshot_is_revalidated_even_if_built_through_unchecked_model_copy(orders):
    invalid = snapshot().model_copy(update={"terms": TERMS.model_copy(update={"days": False})})
    with pytest.raises(ValidationError):
        await reserve(orders, purchased=invalid)
    assert await count(orders) == 0


async def test_unknown_customer_or_missing_period_leaves_no_order(orders):
    with pytest.raises(OrderUnavailable):
        await reserve(orders, customer="unknown-customer")
    async with orders.database.transaction() as connection:
        await connection.execute("DELETE FROM catalog_periods WHERE offer_key='example'")
    with pytest.raises(aiosqlite.IntegrityError):
        await reserve(orders)
    assert await count(orders) == 0


@pytest.mark.parametrize("source_key", ["", "x" * 32, "A" * 32, "a" * 33])
async def test_malformed_source_identity_never_creates_a_reservation(orders, source_key):
    with pytest.raises(ValidationError):
        await reserve(orders, request=source_key)
    assert await count(orders) == 0


@pytest.mark.parametrize("value", [True, 1.5, "100", -1, 9223372036854775808])
def test_money_never_coerces_booleans_floats_strings_or_out_of_range_values(value):
    with pytest.raises(ValidationError):
        Charge(base_minor=value)


def test_discount_cannot_exceed_the_charge_and_free_change_is_explicit():
    with pytest.raises(ValidationError):
        Charge(base_minor=100, discount_minor=101)
    free = snapshot(OrderKind.CHANGE).model_dump()
    free["charge"] = {"base_minor": 0, "discount_minor": 0}
    assert OrderSnapshot.model_validate(free).charge.amount_minor == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"subscription_id": "subscription-one", "subscription_revision": None},
        {"kind": "renew", "subscription_id": None, "subscription_revision": None},
        {"charge": {"base_minor": 123, "discount_minor": 0}},
    ],
)
def test_snapshot_rejects_missing_target_revision_and_unexplained_purchase_price(changes):
    value = {**snapshot().model_dump(), **changes}
    with pytest.raises(ValidationError):
        OrderSnapshot.model_validate(value)


async def test_schema25_upgrade_preserves_customer_policy_and_empty_ledger(tmp_path, monkeypatch):
    database = Database(tmp_path / "upgrade.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:25])
        await migrations.migrate(database)
    customers = CustomerRepository(database)
    original = await customers.observe(
        TelegramIdentity(telegram_id=100, username=None, first_name="One"), NOW
    )
    policy = await FeatureRepository(database).get()
    await migrations.migrate(database)
    await migrations.migrate(database)
    assert await customers.get(100) == original
    assert await FeatureRepository(database).get() == policy
    assert await OrderLedger(database).active(original.reference) is None
