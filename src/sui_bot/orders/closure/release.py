"""Release local reservations without forging remote cancellation evidence."""

SCHEMA = (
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
       LEFT JOIN invoice_dismissals d ON d.order_id=o.id
       WHERE r.phase='claimed' OR (a.order_id IS NULL AND f.order_id IS NULL
          AND e.order_id IS NULL AND (p.order_id IS NOT NULL
              OR (c.order_id IS NULL AND d.order_id IS NULL)))""",
    # Existing dismissals also release their own unpaid hold on upgrade.
    """DELETE FROM commercial_order_holds
       WHERE order_id IN (SELECT order_id FROM invoice_dismissals)
       AND order_id NOT IN (SELECT order_id FROM service_fences)
       AND order_id NOT IN (SELECT order_id FROM payment_adjustments)
       AND order_id NOT IN (SELECT order_id FROM commercial_access_applications)
       AND order_id NOT IN (SELECT order_id FROM settlement_evidence
                            WHERE state IN ('review','disputed'))""",
)
