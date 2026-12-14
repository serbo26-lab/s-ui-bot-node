"""Native guards protect the same global creation boundary as application admission."""

SCHEMA = (
    """CREATE TRIGGER unresolved_order_blocks_new_hold BEFORE INSERT ON commercial_order_holds
        WHEN EXISTS (SELECT 1 FROM commercial_orders o
                     LEFT JOIN payment_receipts p ON p.order_id=o.id
                     LEFT JOIN commercial_order_closures c ON c.order_id=o.id
                     WHERE o.customer_ref=NEW.customer_ref
                       AND (p.order_id IS NOT NULL OR (o.id!=NEW.order_id AND c.order_id IS NULL)))
        BEGIN SELECT RAISE(ABORT,'Unresolved rights block new billing'); END""",
    """CREATE TRIGGER unresolved_order_blocks_create_claim BEFORE UPDATE ON invoice_creation_intents
        WHEN NEW.phase='requested' AND EXISTS (
            SELECT 1 FROM commercial_orders target
            JOIN commercial_orders prior ON prior.customer_ref=target.customer_ref
            LEFT JOIN payment_receipts p ON p.order_id=prior.id
            LEFT JOIN commercial_order_closures c ON c.order_id=prior.id
            WHERE target.id=NEW.order_id
              AND (p.order_id IS NOT NULL OR (prior.id!=NEW.order_id AND c.order_id IS NULL)))
        BEGIN SELECT RAISE(ABORT,'Unresolved rights block invoice sending'); END""",
)
