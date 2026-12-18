"""Source-column compatibility with invented HOTFIX166 payment evidence."""

import json
import sqlite3
from contextlib import closing

import pytest

from sui_bot.migration.hotfix166_payments import records
from tests.trial_fixtures import NOW

SCHEMA = """
CREATE TABLE payments(
    id, user_id, kind, tarif_key, period_key, provider, provider_charge_id,
    status, provider_status, application_status, amount, discount_amount, currency,
    created_at, applied_at
);
CREATE TABLE payment_events(id, payment_id, payment_method, event_type, details_json, created_at,
actor_id,actor_type);
"""


@pytest.mark.parametrize(
    "old_status,event,expected",
    [
        ("success", True, (4600, 5200, False)),
        ("processing", False, (None, None, True)),
    ],
)
def test_legacy_invoice_evidence_does_not_conflate_customer_total(old_status, event, expected):
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)
        stamp = NOW.timestamp()
        conn.execute(
            "INSERT INTO payments VALUES(1,100,'renew','prior','month','platega','xyz',"
            "?,'CONFIRMED',?,46,0,'RUB',?,?)",
            (
                old_status,
                "applied" if event else "recovery_required",
                stamp,
                stamp if event else None,
            ),
        )
        if event:
            facts = {"transaction_id": "xyz", "currency": "RUB", "payload": "synthetic"}
            body = json.dumps(
                {
                    "mismatches": [],
                    "verification": {
                        "expected": facts | {"amount": "46"},
                        "actual": facts | {"amount": "52", "verified_order_amount": "46"},
                    },
                }
            )
            conn.execute(
                "INSERT INTO payment_events VALUES(1,1,'platega','provider_payment_verified',"
                "?,?,NULL,'system')",
                (body, stamp),
            )
        (item,) = records(conn, (), {"prior": "example"})
        assert item.offer == "example"
        assert item.id == "1"
        actual = item.verified_minor, item.received_minor, item.unresolved
        assert actual == expected


@pytest.fixture
def payments():
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT INTO payments VALUES(1,100,'renew','prior','month','platega','xyz',"
            "'failed','CANCELED','failed',46,1,'RUB',?,NULL)",
            (NOW.timestamp(),),
        )
        yield conn


@pytest.mark.parametrize("currency", ["USD", "XTR", None])
def test_review_cannot_relabel_unsupported_currency_as_rubles(payments, currency):
    reviewed = records(payments, (), {})
    payments.execute("UPDATE payments SET currency=?", (currency,))
    for overrides in ((), reviewed):
        with pytest.raises(ValueError, match="currency"):
            records(payments, overrides, {})


def test_review_keeps_the_discount_and_requires_unique_payment_identity(payments):
    reviewed = records(payments, (), {})
    assert records(payments, reviewed, {}) == reviewed
    with pytest.raises(ValueError, match="Duplicate reviewed"):
        records(payments, reviewed * 2, {})
    payments.execute("UPDATE payments SET discount_amount=2")
    with pytest.raises(ValueError, match="amounts"):
        records(payments, reviewed, {})


def test_stars_classification_preserves_units_even_for_excluded_tests(payments):
    payments.execute("UPDATE payments SET provider='stars', currency='XTR', discount_amount=0")
    (live,) = records(payments, (), {})
    assert live.charge is None
    assert live.stars == 46
    assert records(payments, (live,), {}) == (live,)
    excluded = live.model_copy(update={"provider": "test_stars"})
    assert records(payments, (excluded,), {}) == (excluded,)
    payments.execute("UPDATE payments SET amount=47")
    for item in (live, excluded):
        with pytest.raises(ValueError, match="amounts"):
            records(payments, (item,), {})
    payments.execute("UPDATE payments SET currency='RUB'")
    with pytest.raises(ValueError, match="currency"):
        records(payments, (excluded,), {})


def verify_payment(payments, *, identifier=1, received=46):
    facts = {"transaction_id": "xyz", "currency": "RUB", "payload": "synthetic"}
    body = json.dumps(
        {
            "mismatches": [],
            "verification": {
                "expected": facts | {"amount": 46},
                "actual": facts | {"amount": received, "verified_order_amount": 46},
            },
        }
    )
    payments.execute(
        "INSERT INTO payment_events VALUES(?,1,'platega','provider_payment_verified',"
        "?,?,NULL,'system')",
        (identifier, body, NOW.timestamp()),
    )


def test_stale_review_cannot_hide_a_late_payment_or_fabricate_execution(payments):
    early = records(payments, (), {})
    assert early[0].status == "CANCELED"
    payments.execute(
        "UPDATE payments SET status='processing',provider_status='CONFIRMED',"
        "application_status='recovery_required'"
    )
    verify_payment(payments)
    (late,) = records(payments, (), {})
    assert late.verified_minor == 4600
    assert late.unresolved
    assert not late.applied_at
    assert records(payments, (late,), {}) == (late,)
    forged = late.model_copy(update={"unresolved": False, "applied_at": NOW})
    for overrides in (early, (forged,)):
        with pytest.raises(ValueError, match="current source evidence"):
            records(payments, overrides, {})
    payments.execute(
        "UPDATE payments SET status='success',application_status='applied',applied_at=?",
        (NOW.timestamp(),),
    )
    with pytest.raises(ValueError, match="current source evidence"):
        records(payments, (late,), {})
    (applied,) = records(payments, (), {})
    assert applied.applied_at == NOW
    assert not applied.unresolved
    payments.execute("UPDATE payments SET provider_status='CHARGEBACKED'")
    with pytest.raises(ValueError, match="current source evidence"):
        records(payments, (applied,), {})
    (adjusted,) = records(payments, (), {})
    assert adjusted.verified_minor == 4600
    assert adjusted.unresolved


def test_repeated_payment_proof_retains_timeline_and_rejects_conflicting_gross(payments):
    verify_payment(payments)
    verify_payment(payments, identifier=2)
    (item,) = records(payments, (), {})
    assert [event.id for event in item.events] == [1, 2]
    verify_payment(payments, identifier=3, received=53)
    for overrides in ((), (item,)):
        with pytest.raises(ValueError, match="Conflicting provider amounts"):
            records(payments, overrides, {})


def test_attempt_methods_remain_separate_from_verification_and_review(payments):
    verify_payment(payments)
    payments.executemany(
        "INSERT INTO payment_events VALUES(?,1,?,'retry_pending',?,?,NULL,'system')",
        [
            (i, method, '{"payment_method":"nested"}', NOW.timestamp())
            for i, method in ((3, "Legacy A"), (2, "Legacy B"), (4, ""), (5, None))
        ],
    )
    (review,) = records(payments, (), {})
    assert review.method is None
    assert review.verified_minor == 4600
    assert [(e.id, e.payment_method) for e in review.events] == [
        (1, "platega"),
        (2, "Legacy B"),
        (3, "Legacy A"),
        (4, ""),
        (5, None),
    ]
    assert review.events[1].details == {"payment_method": "nested"}
    assert records(payments, (review,), {}) == (review,)
    payments.execute("UPDATE payment_events SET payment_method='Legacy C' WHERE id=2")
    (updated,) = records(payments, (), {})
    assert updated.events[1].payment_method == "Legacy C"
    with pytest.raises(ValueError, match="current source evidence"):
        records(payments, (review,), {})


def test_old_event_without_a_method_keeps_its_serialized_shape(payments):
    payments.execute(
        "INSERT INTO payment_events VALUES(1,1,NULL,'retry_pending','{}',?,NULL,'system')",
        (NOW.timestamp(),),
    )
    (order,) = records(payments, (), {})
    raw = order.model_dump_json()
    assert "payment_method" not in json.loads(raw)["events"][0]
    assert order.model_validate_json(raw).model_dump_json() == raw
    payments.execute("UPDATE payment_events SET payment_method='platega'")
    with pytest.raises(ValueError, match="current source evidence"):
        records(payments, (order,), {})
