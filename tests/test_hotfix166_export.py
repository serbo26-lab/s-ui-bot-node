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
