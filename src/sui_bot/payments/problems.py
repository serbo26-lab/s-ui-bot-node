"""Read current payment exceptions without changing money or entitlement state."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta

from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp

# A failed verification deliberately has no trusted order_id on the provider read.
# Link through the local payment reference, never through the provider payload.
# A transport failure does not clear a previous mismatch.
CONFLICT = """EXISTS (
    SELECT 1 FROM payment_references ref
    JOIN platega_reconciliation_signals sig USING(merchant_id,transaction_id)
    WHERE ref.order_id=o.id AND sig.failure_streak>0
    AND (SELECT r.code FROM platega_reconciliation_reads r
         WHERE r.merchant_id=ref.merchant_id AND r.transaction_id=ref.transaction_id
           AND r.code NOT GLOB 'provider_*'
         ORDER BY r.sequence DESC LIMIT 1)
        IN ('verification_amount','verification_currency','verification_merchant',
            'verification_payload','verification_transaction','reference_conflict',
            'local_integrity_error','data_invalid')
)"""
CORRECTION = """EXISTS (
    SELECT 1 FROM service_corrections sc WHERE sc.order_id=o.id AND sc.phase='review'
)"""

# Service and financial evidence are independent. A refund or dispute has its
# own delivery channel. Do not announce a successful recovery on either one.
QUERY = f"""
SELECT o.id, c.telegram_id, o.kind, o.amount_minor,
    CASE
      WHEN {CORRECTION} THEN 'correction'
      WHEN {CONFLICT} THEN 'verification'
      WHEN EXISTS (SELECT 1 FROM payment_adjustments adj
                   WHERE adj.order_id=o.id AND adj.state!='partial') THEN NULL
      WHEN a.phase='applied' AND p.order_id IS NOT NULL THEN 'applied'
      WHEN p.order_id IS NULL THEN NULL
      WHEN e.order_id IS NOT NULL THEN 'expired'
      WHEN n.outcome='rejected' THEN 'rejected'
      WHEN p.verified_at<=:cutoff THEN 'delayed'
    END AS reason
FROM commercial_orders o JOIN customers c ON c.customer_ref=o.customer_ref
LEFT JOIN payment_receipts p ON p.order_id=o.id
LEFT JOIN commercial_access_applications a ON a.order_id=o.id
LEFT JOIN expired_access_changes e ON e.order_id=o.id
LEFT JOIN native_edit_receipts n ON n.application=o.id
WHERE o.amount_minor>0
"""

# Limit the scan to unfinished orders, current verification failures, refund
# reviews and orders for which a recovery message could be due.
CANDIDATES = """ AND o.id IN (
    SELECT r.order_id FROM payment_receipts r
    LEFT JOIN commercial_access_applications app ON app.order_id=r.order_id
    WHERE app.phase IS NULL OR app.phase!='applied'
    UNION SELECT ref.order_id FROM payment_references ref
      JOIN platega_reconciliation_signals sig USING(merchant_id,transaction_id)
      WHERE sig.failure_streak>0
    UNION SELECT order_id FROM service_corrections WHERE phase='review'
    UNION SELECT value FROM json_each(:watch)
)"""


@dataclass(frozen=True)
class Status:
    order: str
    owner: int
    kind: str
    amount_minor: int
    reason: str


async def statuses(
    db: Database, now: datetime, key: str | None = None, *, watch: tuple[str, ...] = ()
) -> dict[str, Status]:
    async with db.connect() as conn:
        rows = await conn.execute_fetchall(
            QUERY + (" AND o.id=:key" if key else CANDIDATES),
            {
                "key": key,
                "watch": json.dumps(watch),
                "cutoff": to_timestamp(now - timedelta(minutes=5)),
            },
        )
    return {row[0]: Status(*row) for row in rows if row[4]}
