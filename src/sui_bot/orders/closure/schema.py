"""Append-only proof of an owned, positive order closed before any provider send."""

SCHEMA = (
    """CREATE TABLE commercial_order_closures (
        order_id TEXT PRIMARY KEY REFERENCES commercial_orders(id) ON DELETE RESTRICT,
        actor_id INTEGER NOT NULL REFERENCES customers(telegram_id) ON DELETE RESTRICT,
        reason TEXT NOT NULL CHECK(reason='not_requested'),
        closed_at INTEGER NOT NULL
    ) STRICT""",
    """CREATE TRIGGER order_closure_requires_unsent BEFORE INSERT ON commercial_order_closures
        WHEN NOT EXISTS (
            SELECT 1 FROM commercial_orders o
            JOIN customers c ON c.customer_ref=o.customer_ref
            JOIN commercial_order_holds h ON h.order_id=o.id AND h.customer_ref=o.customer_ref
            WHERE o.id=NEW.order_id AND c.telegram_id=NEW.actor_id
              AND o.amount_minor>0 AND o.created_at<=NEW.closed_at
        ) OR EXISTS (SELECT 1 FROM payment_references WHERE order_id=NEW.order_id)
          OR EXISTS (SELECT 1 FROM invoice_creation_intents
                     WHERE order_id=NEW.order_id AND phase!='prepared')
        BEGIN SELECT RAISE(ABORT,'Local order closure requires an unrequested invoice'); END""",
    """CREATE TRIGGER order_closure_no_update BEFORE UPDATE ON commercial_order_closures
        BEGIN SELECT RAISE(ABORT,'Local order closure is immutable'); END""",
    """CREATE TRIGGER order_closure_no_delete BEFORE DELETE ON commercial_order_closures
        BEGIN SELECT RAISE(ABORT,'Local order closure history cannot be deleted'); END""",
    """CREATE TRIGGER closed_order_no_create_claim BEFORE UPDATE ON invoice_creation_intents
        WHEN NEW.phase='requested'
          AND EXISTS (SELECT 1 FROM commercial_order_closures WHERE order_id=NEW.order_id)
        BEGIN SELECT RAISE(ABORT,'A locally closed order cannot send an invoice'); END""",
)
