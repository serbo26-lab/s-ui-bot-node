"""Close a verified refund only if no native command has ever been claimed."""

SCHEMA = (
    """CREATE TABLE refunded_before_service (
        order_id TEXT PRIMARY KEY REFERENCES payment_receipts(order_id),
        adjustment_id INTEGER NOT NULL UNIQUE REFERENCES payment_adjustments(id)
    ) STRICT""",
    """CREATE TRIGGER require_unsent_refund BEFORE INSERT ON refunded_before_service
       WHEN EXISTS (SELECT 1 FROM commercial_access_applications WHERE order_id=NEW.order_id)
       OR NOT EXISTS (
         SELECT 1 FROM payment_adjustments p JOIN payment_receipts r ON r.order_id=p.order_id
         WHERE p.id=NEW.adjustment_id AND p.order_id=NEW.order_id AND p.state='full'
           AND p.cumulative=r.received_amount_minor)
       BEGIN SELECT RAISE(ABORT,'Full refund before native claim required'); END""",
    """CREATE TRIGGER release_refunded_hold AFTER INSERT ON refunded_before_service
       BEGIN DELETE FROM commercial_order_holds WHERE order_id=NEW.order_id; END""",
    *(
        f"""CREATE TRIGGER refunded_service_no_{action} BEFORE {action} ON refunded_before_service
            BEGIN SELECT RAISE(ABORT,'Preserve the unsent refund outcome'); END"""
        for action in ("update", "delete")
    ),
    """CREATE TRIGGER settle_unsent_refund AFTER INSERT ON payment_adjustments
       WHEN NEW.state='full' AND NOT EXISTS (
         SELECT 1 FROM commercial_access_applications WHERE order_id=NEW.order_id)
       BEGIN INSERT INTO refunded_before_service VALUES(NEW.order_id,NEW.id); END""",
    # Existing v60 data must be recovered without a second provider event.
    """INSERT INTO refunded_before_service
       SELECT p.order_id,p.id FROM payment_adjustments p
       JOIN payment_receipts r ON r.order_id=p.order_id AND r.received_amount_minor=p.cumulative
       WHERE p.state='full' AND NOT EXISTS (
          SELECT 1 FROM commercial_access_applications WHERE order_id=p.order_id)""",
    "DROP VIEW service_authorizations",
    """CREATE VIEW service_authorizations AS
       SELECT order_id,min(stamp) AS created_at FROM (
         SELECT order_id,created_at AS stamp FROM paid_order_obligations UNION ALL
         SELECT order_id,authorized_at FROM manual_fulfillments UNION ALL
         SELECT d.order_id,d.confirmed_at FROM access_decisions d
          JOIN commercial_orders o ON o.id=d.order_id WHERE o.amount_minor=0 AND o.kind='change'
       ) rights WHERE NOT EXISTS (
          SELECT 1 FROM refunded_before_service f WHERE f.order_id=rights.order_id
       ) GROUP BY order_id""",
    # Use receipt history directly, including money received after a local closure.
    """CREATE VIEW unresolved_service AS
       SELECT o.id,o.customer_ref,o.created_at,p.order_id IS NOT NULL AS paid
       FROM commercial_orders o
       LEFT JOIN service_fences p ON p.order_id=o.id
       LEFT JOIN commercial_order_closures c ON c.order_id=o.id
       LEFT JOIN commercial_access_applications a ON a.order_id=o.id AND a.phase='applied'
       LEFT JOIN service_corrections r ON r.order_id=o.id
       LEFT JOIN refunded_before_service f ON f.order_id=o.id
       WHERE r.phase='claimed' OR (a.order_id IS NULL AND f.order_id IS NULL
          AND (p.order_id IS NOT NULL OR c.order_id IS NULL))""",
    "DROP TRIGGER unresolved_order_blocks_new_hold",
    "DROP TRIGGER unresolved_order_blocks_create_claim",
    """CREATE TRIGGER unresolved_order_blocks_new_hold BEFORE INSERT ON commercial_order_holds
       WHEN EXISTS (SELECT 1 FROM refunded_before_service WHERE order_id=NEW.order_id)
         OR EXISTS (SELECT 1 FROM unresolved_service WHERE customer_ref=NEW.customer_ref
                    AND (paid OR id!=NEW.order_id))
       BEGIN SELECT RAISE(ABORT,'Unresolved rights block new billing'); END""",
    """CREATE TRIGGER unresolved_order_blocks_create_claim BEFORE UPDATE ON invoice_creation_intents
       WHEN NEW.phase='requested' AND (
         EXISTS (SELECT 1 FROM refunded_before_service WHERE order_id=NEW.order_id)
         OR EXISTS (SELECT 1 FROM commercial_orders target JOIN unresolved_service prior
                    ON prior.customer_ref=target.customer_ref WHERE target.id=NEW.order_id
                    AND (prior.paid OR prior.id!=NEW.order_id)))
       BEGIN SELECT RAISE(ABORT,'Unresolved rights block invoice sending'); END""",
)
