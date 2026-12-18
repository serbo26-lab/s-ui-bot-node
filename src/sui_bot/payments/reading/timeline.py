"""Chronological order facts without raw provider, callback or Telegram payloads."""

from dataclasses import dataclass
from datetime import datetime

import aiosqlite

from sui_bot.storage.timestamps import from_timestamp

EVENTS = """
 SELECT created_at AS at,'created' AS kind,kind AS code FROM commercial_orders WHERE id=:key
 UNION ALL SELECT prepared_at,'prepared',NULL FROM invoice_creation_intents WHERE order_id=:key
 UNION ALL SELECT started_at,'requested',NULL FROM invoice_creation_intents WHERE order_id=:key
 UNION ALL SELECT completed_at,'invoice',phase FROM invoice_creation_intents WHERE order_id=:key
 UNION ALL SELECT observed_at,'checked',code FROM platega_reconciliation_reads WHERE order_id=:key
 UNION ALL SELECT verified_at,'received',NULL FROM payment_receipts WHERE order_id=:key
 UNION ALL SELECT observed_at,'recovered',NULL
 FROM payment_recovery_observations WHERE order_id=:key
 UNION ALL SELECT authorized_at,'manual',NULL FROM manual_fulfillments WHERE order_id=:key
 UNION ALL SELECT closed_at,'closed',reason FROM commercial_order_closures WHERE order_id=:key
 UNION ALL SELECT requested_at,'dismissed',NULL FROM invoice_dismissals WHERE order_id=:key
 UNION ALL SELECT detected_at,'change_expired',NULL FROM expired_access_changes WHERE order_id=:key
 UNION ALL SELECT claimed_at,'claimed',NULL FROM commercial_access_applications WHERE order_id=:key
 UNION ALL SELECT recorded_at,'native_'||outcome,NULL
 FROM native_edit_receipts WHERE application=:key
 UNION ALL SELECT recorded_at,'inverse_'||outcome,NULL
 FROM native_edit_receipts WHERE correction=:key
 UNION ALL SELECT a.observed_at,
 CASE WHEN e.outcome='acknowledged' THEN 'executed' ELSE 'observed' END,NULL
 FROM commercial_access_applications a
 LEFT JOIN native_edit_receipts e ON e.application=a.order_id WHERE a.order_id=:key
 UNION ALL SELECT finished_at,'notice',state FROM delivery_notices WHERE order_id=:key
 UNION ALL SELECT observed_at,'adjusted',state FROM payment_adjustments WHERE order_id=:key
 UNION ALL SELECT p.observed_at,'refunded_before_service',NULL FROM refunded_before_service f
 JOIN payment_adjustments p ON p.id=f.adjustment_id WHERE f.order_id=:key
"""


@dataclass(frozen=True)
class Event:
    at: datetime
    kind: str
    code: str | None


async def events(conn: aiosqlite.Connection, key: str, page: int) -> tuple[tuple[Event, ...], int]:
    query = " FROM (" + EVENTS + ") WHERE at IS NOT NULL"
    async with conn.execute("SELECT COUNT(*)" + query, {"key": key}) as cur:
        count = await cur.fetchone()
    async with conn.execute(
        "SELECT at,kind,code" + query + " ORDER BY at DESC,kind,code LIMIT 12 OFFSET :start",
        {"key": key, "start": page * 12},
    ) as cur:
        rows = tuple(Event(from_timestamp(row[0]), row[1], row[2]) for row in await cur.fetchall())
    return rows, (count[0] + 11) // 12 if count else 0
