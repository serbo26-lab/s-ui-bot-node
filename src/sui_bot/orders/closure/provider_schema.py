"""Keep local history while adding fenced provider-cancellation provenance."""

from sui_bot.orders.closure.schema import SCHEMA as LOCAL_SCHEMA

SCHEMA = (
    "DROP TRIGGER closed_order_no_create_claim",
    "DROP TRIGGER order_closure_requires_unsent",
    "DROP TRIGGER order_closure_no_update",
    "DROP TRIGGER order_closure_no_delete",
    """CREATE TABLE commercial_order_closures_next (
        order_id TEXT PRIMARY KEY REFERENCES commercial_orders(id) ON DELETE RESTRICT,
        actor_id INTEGER REFERENCES customers(telegram_id) ON DELETE RESTRICT,
        reason TEXT NOT NULL CHECK(reason IN ('not_requested','provider_canceled')),
        closed_at INTEGER NOT NULL,
        provider_read_id TEXT REFERENCES platega_reconciliation_reads(id) ON DELETE RESTRICT,
        CHECK((reason='not_requested' AND actor_id IS NOT NULL AND provider_read_id IS NULL)
           OR (reason='provider_canceled' AND actor_id IS NULL AND provider_read_id IS NOT NULL))
    ) STRICT""",
    """INSERT INTO commercial_order_closures_next(order_id,actor_id,reason,closed_at)
        SELECT order_id,actor_id,reason,closed_at FROM commercial_order_closures""",
    "DROP TABLE commercial_order_closures",
    "ALTER TABLE commercial_order_closures_next RENAME TO commercial_order_closures",
    """CREATE TRIGGER order_closure_requires_unsent BEFORE INSERT ON commercial_order_closures
        WHEN NEW.reason='not_requested' AND (NOT EXISTS (
            SELECT 1 FROM commercial_orders o
            JOIN customers c ON c.customer_ref=o.customer_ref
            JOIN commercial_order_holds h ON h.order_id=o.id AND h.customer_ref=o.customer_ref
            WHERE o.id=NEW.order_id AND c.telegram_id=NEW.actor_id
              AND o.amount_minor>0 AND o.created_at<=NEW.closed_at
        ) OR EXISTS (SELECT 1 FROM payment_references WHERE order_id=NEW.order_id)
          OR EXISTS (SELECT 1 FROM invoice_creation_intents
                     WHERE order_id=NEW.order_id AND phase!='prepared'))
        BEGIN SELECT RAISE(ABORT,'Local order closure requires an unrequested invoice'); END""",
    """CREATE TRIGGER order_closure_requires_canceled BEFORE INSERT ON commercial_order_closures
        WHEN NEW.reason='provider_canceled' AND (EXISTS (
            SELECT 1 FROM payment_receipts WHERE order_id=NEW.order_id
        ) OR NOT EXISTS (
            SELECT 1 FROM platega_reconciliation_reads r
            JOIN payment_references p ON p.order_id=r.order_id
                AND p.merchant_id=r.merchant_id AND p.transaction_id=r.transaction_id
            JOIN commercial_orders o ON o.id=p.order_id
            JOIN platega_reconciliation_signals q ON q.merchant_id=r.merchant_id
                AND q.transaction_id=r.transaction_id AND q.lease_token=r.id
                AND q.lease_generation=r.generation AND q.requested_generation=r.generation
            WHERE r.id=NEW.provider_read_id AND r.order_id=NEW.order_id AND r.code='matched'
                AND o.created_at<=NEW.closed_at AND r.observed_at<=NEW.closed_at
                AND json_extract(r.evidence_json,'$.provider_status')='CANCELED'
                AND json_extract(r.evidence_json,'$.payload')=p.payload
                AND json_extract(r.evidence_json,'$.order_amount_minor')=o.amount_minor
        )) BEGIN
            SELECT RAISE(ABORT,'Closure requires a current independently canceled payment');
        END""",
    *LOCAL_SCHEMA[2:],
)
