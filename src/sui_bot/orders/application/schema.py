"""A durable bot-owned send claim and native readback for a funded order."""

SCHEMA = (
    """CREATE TABLE commercial_access_applications (
        order_id TEXT PRIMARY KEY REFERENCES paid_order_obligations(order_id) ON DELETE RESTRICT,
        panel_key TEXT NOT NULL CHECK(length(panel_key)>0),
        target_json TEXT NOT NULL CHECK(json_valid(target_json)),
        conversion_json TEXT CHECK(conversion_json IS NULL OR json_valid(conversion_json)),
        claimed_at INTEGER NOT NULL,
        phase TEXT NOT NULL CHECK(phase IN ('claimed','needs_review','applied')),
        native_client_id INTEGER CHECK(native_client_id>0),
        observed_at INTEGER CHECK(observed_at>=claimed_at),
        CHECK((phase='applied' AND native_client_id IS NOT NULL AND observed_at IS NOT NULL)
           OR (phase!='applied' AND native_client_id IS NULL AND observed_at IS NULL))
    ) STRICT""",
    """CREATE TRIGGER application_requires_paid_claim
        BEFORE INSERT ON commercial_access_applications
        WHEN NEW.phase!='claimed' OR NOT EXISTS (
            SELECT 1 FROM paid_order_obligations p
            WHERE p.order_id=NEW.order_id AND p.created_at<=NEW.claimed_at)
        BEGIN SELECT RAISE(ABORT,'Application requires a funded native send claim'); END""",
    """CREATE TRIGGER application_claim_immutable BEFORE UPDATE ON commercial_access_applications
        WHEN OLD.order_id!=NEW.order_id OR OLD.panel_key!=NEW.panel_key
          OR OLD.target_json!=NEW.target_json OR OLD.conversion_json IS NOT NEW.conversion_json
          OR OLD.claimed_at!=NEW.claimed_at
          OR OLD.phase='applied' OR NEW.phase='claimed'
        BEGIN SELECT RAISE(ABORT,'Native send claim and applied evidence are immutable'); END""",
    """CREATE TRIGGER application_no_delete BEFORE DELETE ON commercial_access_applications
        BEGIN SELECT RAISE(ABORT,'Native application history cannot be deleted'); END""",
    "DROP TRIGGER unresolved_order_blocks_new_hold",
    "DROP TRIGGER unresolved_order_blocks_create_claim",
    """CREATE TRIGGER unresolved_order_blocks_new_hold BEFORE INSERT ON commercial_order_holds
        WHEN EXISTS (
            SELECT 1 FROM commercial_orders o
            LEFT JOIN payment_receipts p ON p.order_id=o.id
            LEFT JOIN commercial_order_closures c ON c.order_id=o.id
            LEFT JOIN commercial_access_applications a ON a.order_id=o.id AND a.phase='applied'
            WHERE o.customer_ref=NEW.customer_ref AND a.order_id IS NULL
              AND (p.order_id IS NOT NULL OR (o.id!=NEW.order_id AND c.order_id IS NULL)))
        BEGIN SELECT RAISE(ABORT,'Unresolved rights block new billing'); END""",
    """CREATE TRIGGER unresolved_order_blocks_create_claim BEFORE UPDATE ON invoice_creation_intents
        WHEN NEW.phase='requested' AND EXISTS (
            SELECT 1 FROM commercial_orders target
            JOIN commercial_orders prior ON prior.customer_ref=target.customer_ref
            LEFT JOIN payment_receipts p ON p.order_id=prior.id
            LEFT JOIN commercial_order_closures c ON c.order_id=prior.id
            LEFT JOIN commercial_access_applications a ON a.order_id=prior.id AND a.phase='applied'
            WHERE target.id=NEW.order_id AND a.order_id IS NULL
              AND (p.order_id IS NOT NULL OR (prior.id!=NEW.order_id AND c.order_id IS NULL)))
        BEGIN SELECT RAISE(ABORT,'Unresolved rights block invoice sending'); END""",
)
