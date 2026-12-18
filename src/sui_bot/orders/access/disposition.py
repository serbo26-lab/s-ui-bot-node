"""Record an unfulfillable reviewed change before any native write."""

from datetime import datetime

import aiosqlite

from sui_bot.storage.timestamps import to_timestamp

SCHEMA = (
    """CREATE TABLE expired_access_changes(
        order_id TEXT PRIMARY KEY REFERENCES access_decisions(order_id),
        detected_at INTEGER NOT NULL
    ) STRICT""",
    """CREATE TRIGGER expired_access_change_requires_unsent
       BEFORE INSERT ON expired_access_changes
       WHEN EXISTS (SELECT 1 FROM commercial_access_applications WHERE order_id=NEW.order_id)
       OR NOT EXISTS (
          SELECT 1 FROM service_authorizations s
          JOIN commercial_orders o ON o.id=s.order_id AND o.kind='change'
          JOIN access_decisions d ON d.order_id=o.id
          JOIN access_reviews r ON r.request_key=d.request_key
          WHERE s.order_id=NEW.order_id AND s.created_at<=NEW.detected_at
          AND json_extract(r.proposal,'$.full')=0
          AND json_extract(r.proposal,'$.previous_expiry')>0
          AND json_extract(r.proposal,'$.previous_expiry')<=NEW.detected_at/1000000)
       BEGIN SELECT RAISE(ABORT,'An authorized expired change with no native claim is required');
       END""",
    """CREATE TRIGGER expired_access_change_blocks_native_claim
       BEFORE INSERT ON commercial_access_applications
       WHEN EXISTS (SELECT 1 FROM expired_access_changes WHERE order_id=NEW.order_id)
       BEGIN SELECT RAISE(ABORT,'An expired change cannot claim native application'); END""",
    *(
        f"""CREATE TRIGGER expired_access_change_no_{action}
            BEFORE {action} ON expired_access_changes
            BEGIN SELECT RAISE(ABORT,'Preserve the expired change outcome'); END"""
        for action in ("update", "delete")
    ),
    """CREATE TRIGGER expired_free_change_releases_hold AFTER INSERT ON expired_access_changes
       WHEN EXISTS (SELECT 1 FROM commercial_orders WHERE id=NEW.order_id AND amount_minor=0)
       BEGIN DELETE FROM commercial_order_holds WHERE order_id=NEW.order_id; END""",
    "DROP VIEW unresolved_service",
    """CREATE VIEW unresolved_service AS
       SELECT o.id,o.customer_ref,o.created_at,p.order_id IS NOT NULL AS paid
       FROM commercial_orders o
       LEFT JOIN service_fences p ON p.order_id=o.id
       LEFT JOIN commercial_order_closures c ON c.order_id=o.id
       LEFT JOIN commercial_access_applications a ON a.order_id=o.id AND a.phase='applied'
       LEFT JOIN service_corrections r ON r.order_id=o.id
       LEFT JOIN refunded_before_service f ON f.order_id=o.id
       LEFT JOIN expired_access_changes e ON e.order_id=o.id AND o.amount_minor=0
       WHERE r.phase='claimed' OR (a.order_id IS NULL AND f.order_id IS NULL
          AND e.order_id IS NULL AND (p.order_id IS NOT NULL OR c.order_id IS NULL))""",
)


async def record_expiry(connection: aiosqlite.Connection, key: str, now: datetime) -> None:
    await connection.execute(
        "INSERT INTO expired_access_changes SELECT order_id,? FROM service_authorizations "
        "WHERE order_id=? AND NOT EXISTS ("
        "SELECT 1 FROM commercial_access_applications WHERE order_id=?) "
        "ON CONFLICT(order_id) DO NOTHING",
        (to_timestamp(now), key, key),
    )
