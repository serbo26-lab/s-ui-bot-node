"""Preserve original claims, allow independently authorized manual service and replay."""

from sui_bot.orders.application.schema import SCHEMA as ORIGINAL
from sui_bot.referrals.schema import SCHEMA as REFERRALS

SCHEMA = (
    """CREATE TABLE manual_fulfillments(
        order_id TEXT PRIMARY KEY REFERENCES commercial_orders(id),
        actor_id INTEGER NOT NULL CHECK(actor_id>0), authorized_at INTEGER NOT NULL
    ) STRICT""",
    """CREATE TRIGGER manual_source BEFORE INSERT ON manual_fulfillments
        WHEN NOT EXISTS (SELECT 1 FROM commercial_orders WHERE id=NEW.order_id
          AND amount_minor>0 AND created_at<=NEW.authorized_at)
        OR EXISTS (SELECT 1 FROM payment_receipts WHERE order_id=NEW.order_id)
        OR EXISTS (SELECT 1 FROM invoice_creation_intents WHERE order_id=NEW.order_id
          AND phase IN ('requested','unknown'))
        BEGIN SELECT RAISE(ABORT,'Manual fulfillment is unavailable'); END""",
    """CREATE TRIGGER manual_no_update BEFORE UPDATE ON manual_fulfillments
        BEGIN SELECT RAISE(ABORT,'Manual authorization is immutable'); END""",
    """CREATE TRIGGER manual_no_delete BEFORE DELETE ON manual_fulfillments
        BEGIN SELECT RAISE(ABORT,'Manual authorization cannot be deleted'); END""",
    """CREATE VIEW service_authorizations AS
        SELECT order_id,min(stamp) AS created_at FROM (
         SELECT order_id,created_at AS stamp FROM paid_order_obligations UNION ALL
         SELECT order_id,authorized_at FROM manual_fulfillments
        ) GROUP BY order_id""",
    """CREATE VIEW service_fences AS SELECT order_id FROM payment_receipts
        UNION SELECT order_id FROM manual_fulfillments""",
    # Rebuild under a temporary name. Copy all rows before replacing the bot table.
    ORIGINAL[0]
    .replace("commercial_access_applications", "new_applications")
    .replace("paid_order_obligations(order_id)", "commercial_orders(id)"),
    "INSERT INTO new_applications SELECT * FROM commercial_access_applications",
    *ORIGINAL[4:6],
    "DROP TABLE commercial_access_applications",
    "ALTER TABLE new_applications RENAME TO commercial_access_applications",
    ORIGINAL[1].replace("paid_order_obligations", "service_authorizations"),
    *ORIGINAL[2:4],
    *(sql.replace("payment_receipts", "service_fences") for sql in ORIGINAL[6:]),
    next(sql for sql in REFERRALS if sql.startswith("CREATE TRIGGER referral_on_execution")),
    """CREATE TRIGGER manual_blocks_invoice BEFORE UPDATE ON invoice_creation_intents
       WHEN NEW.phase='requested' AND EXISTS (
       SELECT 1 FROM manual_fulfillments WHERE order_id=NEW.order_id)
       BEGIN SELECT RAISE(ABORT,'Manual fulfillment blocks a fresh charge'); END""",
    """CREATE TABLE delivery_notices(
       order_id TEXT PRIMARY KEY REFERENCES commercial_access_applications(order_id),
       state TEXT NOT NULL CHECK(state IN ('pending','claimed','sent','uncertain')),
       created_at INTEGER NOT NULL, claimed_at INTEGER, finished_at INTEGER
    ) STRICT""",
    """CREATE TRIGGER delivery_on_execution AFTER UPDATE OF phase ON commercial_access_applications
       WHEN NEW.phase='applied' BEGIN
       INSERT INTO delivery_notices(order_id,state,created_at)
         VALUES(NEW.order_id,'pending',NEW.observed_at);
       INSERT INTO trial_endings(grant_id,finished_at,observed_at,reason)
       SELECT g.id,NEW.observed_at,NEW.observed_at,'paid_observed'
       FROM trial_grants g JOIN customers c ON c.telegram_id=g.telegram_id
       JOIN commercial_orders o ON o.customer_ref=c.customer_ref
       WHERE o.id=NEW.order_id AND NEW.conversion_json IS NOT NULL AND g.phase='issued'
       AND g.panel_key=NEW.panel_key AND g.client_id=NEW.native_client_id
       AND json_extract(g.target_json,'$.name')=json_extract(NEW.target_json,'$.name')
       AND g.created_at<=NEW.observed_at
       AND g.sequence=(SELECT MAX(sequence) FROM trial_grants WHERE telegram_id=g.telegram_id)
       ON CONFLICT(grant_id) DO NOTHING;
       END""",
)
