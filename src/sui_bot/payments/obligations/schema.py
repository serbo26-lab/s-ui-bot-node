"""Receipt enrollment and admission guards share the financial writer's commit."""

SCHEMA = (
    """CREATE TABLE paid_order_obligations (
        order_id TEXT PRIMARY KEY REFERENCES payment_receipts(order_id) ON DELETE RESTRICT,
        operation_id TEXT NOT NULL UNIQUE CHECK(operation_id=order_id),
        created_at INTEGER NOT NULL
    ) STRICT""",
    """CREATE TRIGGER paid_obligation_source BEFORE INSERT ON paid_order_obligations
        WHEN NOT EXISTS (SELECT 1 FROM payment_receipts
                         WHERE order_id=NEW.order_id AND verified_at=NEW.created_at)
        BEGIN SELECT RAISE(ABORT,'An obligation requires verified money'); END""",
    """INSERT INTO paid_order_obligations(order_id,operation_id,created_at)
        SELECT order_id,order_id,verified_at FROM payment_receipts""",
    """CREATE TRIGGER payment_receipt_obligation AFTER INSERT ON payment_receipts
        BEGIN INSERT INTO paid_order_obligations(order_id,operation_id,created_at)
              VALUES(NEW.order_id,NEW.order_id,NEW.verified_at); END""",
    """CREATE TRIGGER paid_obligation_no_update BEFORE UPDATE ON paid_order_obligations
        BEGIN SELECT RAISE(ABORT,'Paid obligations are immutable'); END""",
    """CREATE TRIGGER paid_obligation_no_delete BEFORE DELETE ON paid_order_obligations
        BEGIN SELECT RAISE(ABORT,'Paid obligations cannot be discarded'); END""",
)
