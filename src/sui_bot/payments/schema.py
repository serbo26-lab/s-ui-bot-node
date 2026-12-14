"""References and verified money are append-only and cannot rewrite provider identity."""

SCHEMA = (
    """CREATE TABLE payment_references (
        order_id TEXT PRIMARY KEY REFERENCES commercial_orders(id) ON DELETE RESTRICT,
        provider TEXT NOT NULL CHECK(provider='platega'),
        transaction_id TEXT NOT NULL UNIQUE CHECK(length(transaction_id)=36),
        merchant_id TEXT NOT NULL CHECK(length(merchant_id)=36),
        payload TEXT NOT NULL UNIQUE CHECK(length(payload)=38),
        created_at INTEGER NOT NULL
    ) STRICT""",
    """CREATE TABLE payment_receipts (
        order_id TEXT PRIMARY KEY REFERENCES payment_references(order_id) ON DELETE RESTRICT,
        order_amount_minor INTEGER NOT NULL CHECK(order_amount_minor>0),
        received_amount_minor INTEGER NOT NULL CHECK(received_amount_minor>0),
        customer_fee_minor INTEGER NOT NULL CHECK(customer_fee_minor>=0),
        rounding_minor INTEGER NOT NULL CHECK(rounding_minor>=0 AND rounding_minor<100),
        verified_at INTEGER NOT NULL,
        CHECK(received_amount_minor=order_amount_minor+customer_fee_minor+rounding_minor)
    ) STRICT""",
    """CREATE TRIGGER payment_references_no_update BEFORE UPDATE ON payment_references
        BEGIN SELECT RAISE(ABORT,'Provider payment references are immutable'); END""",
    """CREATE TRIGGER payment_references_no_delete BEFORE DELETE ON payment_references
        BEGIN SELECT RAISE(ABORT,'Provider payment history cannot be deleted'); END""",
    """CREATE TRIGGER payment_receipts_no_update BEFORE UPDATE ON payment_receipts
        BEGIN SELECT RAISE(ABORT,'Verified payment evidence is immutable'); END""",
    """CREATE TRIGGER payment_receipts_no_delete BEFORE DELETE ON payment_receipts
        BEGIN SELECT RAISE(ABORT,'Verified payment history cannot be deleted'); END""",
)
