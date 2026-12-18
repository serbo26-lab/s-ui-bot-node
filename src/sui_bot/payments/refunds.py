"""Reconcile cumulative provider refunds independently from entitlement correction."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext

import aiosqlite

from sui_bot.integrations.platega.models import Transaction
from sui_bot.payments.models import PaymentReceipt
from sui_bot.payments.reconciliation.models import ReadAttempt
from sui_bot.storage.timestamps import from_timestamp, to_timestamp

SCHEMA = (
    """CREATE TABLE payment_adjustments (
        id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES commercial_orders(id),
        read_id TEXT NOT NULL UNIQUE REFERENCES platega_reconciliation_reads(id),
        observed_at INTEGER NOT NULL, reported_amount TEXT,
        state TEXT NOT NULL CHECK(state IN ('full','partial','disputed','review')),
        cumulative INTEGER NOT NULL CHECK(cumulative>=0),
        delta INTEGER NOT NULL CHECK(delta>=0 AND delta<=cumulative),
        UNIQUE(order_id,state,cumulative)
    ) STRICT""",
    "CREATE INDEX adjustment_by_time ON payment_adjustments(observed_at)",
    """CREATE UNIQUE INDEX one_full_refund ON payment_adjustments(order_id) WHERE state='full'""",
    """CREATE TRIGGER adjustment_evidence BEFORE INSERT ON payment_adjustments
       WHEN NOT EXISTS (SELECT 1 FROM platega_reconciliation_reads r
       WHERE r.id=NEW.read_id AND r.order_id=NEW.order_id AND r.code='matched'
       AND r.observed_at=NEW.observed_at)
       BEGIN SELECT RAISE(ABORT,'Missing provider evidence'); END""",
    """CREATE TRIGGER reverse_contribution AFTER INSERT ON payment_adjustments
       WHEN NEW.state='full' BEGIN
         INSERT INTO referral_reversals
           SELECT c.order_id,NEW.read_id,NEW.observed_at FROM referral_contributions c
           WHERE c.order_id=NEW.order_id ON CONFLICT(order_id) DO NOTHING;
       END""",
    """CREATE TRIGGER reverse_late_contribution AFTER INSERT ON referral_contributions
       BEGIN INSERT INTO referral_reversals
         SELECT NEW.order_id,p.read_id,p.observed_at FROM payment_adjustments p
         WHERE p.order_id=NEW.order_id AND p.state='full' ON CONFLICT(order_id) DO NOTHING;
       END""",
    *(
        f"""CREATE TRIGGER adjustment_no_{action} BEFORE {action} ON payment_adjustments
       BEGIN SELECT RAISE(ABORT,'Adjustment evidence is immutable'); END"""
        for action in ("update", "delete")
    ),
)


@dataclass(frozen=True)
class Adjustment:
    state: str
    cumulative: int
    observed_at: datetime


async def latest(conn: aiosqlite.Connection, order_id: str) -> Adjustment | None:
    async with conn.execute(
        "SELECT state,cumulative,observed_at FROM payment_adjustments WHERE order_id=? "
        "ORDER BY id DESC LIMIT 1",
        (order_id,),
    ) as cur:
        row = await cur.fetchone()
    return Adjustment(row[0], row[1], from_timestamp(row[2])) if row else None


# Shared by the service gate and the staff Problems filter, including
# disputes observed only after service. The caller aliases commercial_orders
# as o. A verified partial can clarify a prior incomplete partial, never a
# chargeback or dispute. An exact full refund has its own terminal state.
SETTLEMENT_REVIEW = """(
    NOT EXISTS (SELECT 1 FROM payment_adjustments f WHERE f.order_id=o.id AND f.state='full')
    AND (
        COALESCE((SELECT a.state FROM payment_adjustments a WHERE a.order_id=o.id
         ORDER BY a.id DESC LIMIT 1), '') IN ('review','disputed')
        OR EXISTS (
            SELECT 1 FROM payment_recovery_observations r WHERE r.order_id=o.id AND (
                json_extract(r.evidence_json,'$.provider_status') IN ('DISPUTED','CHARGEBACKED')
                OR (json_extract(r.evidence_json,'$.provider_status')='PARTIALLY_REFUNDED'
                    AND NOT EXISTS (
                        SELECT 1 FROM payment_adjustments p WHERE p.order_id=o.id
                        AND p.state='partial' AND p.observed_at>r.observed_at
                    ))
            )
        )
        OR EXISTS (
            SELECT 1 FROM payment_references p JOIN platega_reconciliation_reads r
            ON r.merchant_id=p.merchant_id AND r.transaction_id=p.transaction_id
            AND r.order_id=p.order_id WHERE p.order_id=o.id AND r.code='matched'
            AND json_extract(r.evidence_json,'$.provider_status') IN ('DISPUTED','CHARGEBACKED')
        )
    )
)"""


async def review_required(
    conn: aiosqlite.Connection, order_id: str, adjustment: Adjustment | None
) -> bool:
    """A later receipt preserves money but cannot settle a dispute by itself."""
    if adjustment is not None and adjustment.state != "partial":
        return adjustment.state != "full"
    # Deduplicated adjustments alone can lose the status of an individual GET.
    async with conn.execute(
        f"SELECT 1 FROM commercial_orders o WHERE o.id=? AND {SETTLEMENT_REVIEW}",
        (order_id,),
    ) as cur:
        return await cur.fetchone() is not None


async def blocks_service(conn: aiosqlite.Connection, order_id: str) -> bool:
    adjustment = await latest(conn, order_id)
    if adjustment is not None and adjustment.state == "full":
        return True
    return await review_required(conn, order_id, adjustment)


def classify(value: Transaction, receipt: PaymentReceipt | None, previous: int) -> tuple[str, int]:
    if value.status == "DISPUTED":
        return "disputed", previous
    if receipt is not None and value.refunded_amount is not None:
        with localcontext() as ctx:
            ctx.prec = 96
            cents = value.refunded_amount * Decimal(100)
            received = receipt.evidence.received_amount_minor
            if (
                cents == cents.to_integral_value()
                and previous <= cents <= received
                and value.amount * 100 == received
            ):
                if value.status == "CHARGEBACKED" and cents == received:
                    return "full", received
                if value.status == "PARTIALLY_REFUNDED" and 0 < cents < received:
                    return "partial", int(cents)
    return "review", previous


async def record(
    conn: aiosqlite.Connection,
    attempt: ReadAttempt,
    value: Transaction,
    receipt: PaymentReceipt | None,
) -> None:
    if not attempt.order_id or value.status not in (
        "CHARGEBACKED",
        "PARTIALLY_REFUNDED",
        "DISPUTED",
    ):
        return
    old = await latest(conn, attempt.order_id)
    if old and old.state == "full":
        return
    previous = old.cumulative if old else 0
    state, total = classify(value, receipt, previous)
    await conn.execute(
        "INSERT INTO payment_adjustments(order_id,read_id,observed_at,"
        "state,cumulative,delta,reported_amount)"
        " VALUES(?,?,?,?,?,?,?) ON CONFLICT(order_id,state,cumulative) DO NOTHING",
        (
            attempt.order_id,
            attempt.id,
            to_timestamp(attempt.observed_at),
            state,
            total,
            total - previous,
            str(value.refunded_amount) if value.refunded_amount is not None else None,
        ),
    )
