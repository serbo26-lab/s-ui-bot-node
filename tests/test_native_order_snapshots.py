"""Native orders retain purchased terms without adding identity/revision state to S-UI."""

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from sui_bot.catalog.models import PeriodTerms
from sui_bot.orders.codec import encode, parse_snapshot
from sui_bot.orders.models import NativeOrderSnapshot, OrderConflict, OrderKind, OrderSnapshot
from sui_bot.orders.targets import NativeTarget
from sui_bot.storage.database import Database
from tests.support.order_ledger import OrderLedger
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_orders import NOW, reserve, snapshot
from tests.test_orders import orders as orders
from tests.test_payment_evidence import MERCHANT, TRANSACTION, Reader, observation


def native_snapshot(kind=OrderKind.PURCHASE, *, existing=False):
    original = snapshot(kind)
    shared = original.model_dump(
        exclude={
            "schema_version",
            "panel_id",
            "profile_id",
            "profile_revision",
            "subscription_id",
            "subscription_revision",
        }
    )
    return NativeOrderSnapshot(
        **shared,
        target=NativeTarget(
            panel_key="primary",
            group_name="Example Group Ω",
            group_fingerprint="a" * 64,
            client_id=10 if existing or kind != OrderKind.PURCHASE else None,
            client_name="example-client" if existing or kind != OrderKind.PURCHASE else None,
            client_fingerprint="b" * 64 if existing or kind != OrderKind.PURCHASE else None,
        ),
    )


@pytest.mark.parametrize("kind", list(OrderKind))
def test_native_snapshot_retains_the_purchased_values_and_exact_target_observation(kind):
    saved = native_snapshot(kind)
    body, fingerprint = encode(saved)
    restored = parse_snapshot(body)
    assert restored == saved
    assert restored.schema_version == 2
    assert len(fingerprint) == 64
    assert restored.terms == snapshot(kind).terms
    assert restored.charge == snapshot(kind).charge
    assert restored.target.group_name == "Example Group Ω"
    assert "profile_revision" not in body
    assert "subscription_revision" not in body
    assert "panel_id" not in body
    assert "example-client" not in repr(saved.target)


@pytest.mark.parametrize("kind", list(OrderKind))
def test_historical_v1_and_native_v2_have_distinct_decoders_without_upgrading_bytes(kind):
    old = snapshot(kind)
    body, fingerprint = encode(old)
    restored = parse_snapshot(body)
    assert isinstance(restored, OrderSnapshot)
    assert restored.schema_version == 1
    assert encode(restored) == (body, fingerprint)
    assert json.loads(body)["profile_revision"] == 3


@pytest.mark.parametrize("missing", ["client_id", "client_name", "client_fingerprint"])
def test_existing_target_cannot_lose_part_of_its_exact_native_identity(missing):
    value = native_snapshot(OrderKind.RENEW).model_dump()
    value["target"][missing] = None
    with pytest.raises(ValidationError):
        NativeOrderSnapshot.model_validate(value)


@pytest.mark.parametrize("kind", [OrderKind.RENEW, OrderKind.CHANGE])
def test_nonpurchase_native_order_requires_existing_native_client(kind):
    value = native_snapshot().model_dump()
    value["kind"] = kind
    with pytest.raises(ValidationError):
        NativeOrderSnapshot.model_validate(value)


@pytest.mark.parametrize("version", [True, "2", 2.0, 3])
def test_native_wire_version_is_never_coerced(version):
    value = native_snapshot().model_dump(mode="json")
    value["schema_version"] = version
    with pytest.raises(ValidationError):
        parse_snapshot(json.dumps(value))


def test_unvalidated_nested_copies_cannot_change_exact_native_identity_or_price():
    saved = native_snapshot(OrderKind.RENEW)
    for changed in (
        saved.model_copy(update={"target": saved.target.model_copy(update={"client_id": True})}),
        saved.model_copy(update={"terms": saved.terms.model_copy(update={"price_minor": True})}),
    ):
        with pytest.raises(ValidationError):
            encode(changed)


async def test_real_sql_reservation_replay_restart_and_receipt_support_native_v2(orders):
    purchased = native_snapshot(OrderKind.RENEW)
    saved = await reserve(orders, kind=OrderKind.RENEW, purchased=purchased)
    replay = await reserve(orders, kind=OrderKind.RENEW, purchased=purchased)
    assert saved == replay
    reopened = OrderLedger(Database(orders.database.path))
    assert await reopened.get(saved.id, orders.customer) == saved
    ledger = PaymentEvidenceLedger(orders.database)
    reference = await ledger.register(saved.id, orders.customer, TRANSACTION, MERCHANT, now=NOW)
    receipt = await ledger.verify(
        saved.id,
        orders.customer,
        Reader(observation(SimpleNamespace(reference=reference))),
        now=NOW,
    )
    assert receipt.reference.expected.amount_minor == purchased.charge.amount_minor
    assert await reopened.get(saved.id, orders.customer) == saved
    assert (await reopened.active(orders.customer)).id == saved.id


async def test_later_catalog_change_cannot_reprice_a_native_snapshot(orders):
    purchased = native_snapshot(OrderKind.RENEW)
    saved = await reserve(orders, kind=OrderKind.RENEW, purchased=purchased)
    await orders.drafts.edit_period(
        "example",
        "month",
        PeriodTerms(days=365, price_minor=99999, quota_bytes=None),
        enabled=True,
        expected_revision=2,
        now=NOW + timedelta(seconds=1),
    )
    assert (await orders.ledger.get(saved.id, orders.customer)).snapshot == purchased
    changed = purchased.model_copy(
        update={"target": purchased.target.model_copy(update={"group_name": "Another Group"})}
    )
    with pytest.raises(OrderConflict):
        await reserve(orders, kind=OrderKind.RENEW, purchased=changed)


def test_explicit_free_native_change_remains_distinct_from_a_paid_purchase():
    value = native_snapshot(OrderKind.CHANGE)
    free = value.model_copy(
        update={"charge": value.charge.model_copy(update={"base_minor": 0, "discount_minor": 0})}
    )
    assert parse_snapshot(encode(free)[0]).charge.amount_minor == 0
    wrong = native_snapshot().model_copy(update={"charge": free.charge})
    with pytest.raises(ValidationError):
        encode(wrong)
