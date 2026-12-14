"""Append-only observations are bound to an immutable order/transaction pair."""

SCHEMA = (
    """CREATE TABLE payment_recovery_observations (
        id INTEGER PRIMARY KEY,
        order_id TEXT NOT NULL,
        transaction_id TEXT NOT NULL,
        evidence_json TEXT NOT NULL CHECK(json_valid(evidence_json)),
        evidence_hash TEXT NOT NULL CHECK(length(evidence_hash)=64),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        observed_at INTEGER NOT NULL,
        UNIQUE(order_id,evidence_hash),
        FOREIGN KEY(order_id,transaction_id)
            REFERENCES payment_references(order_id,transaction_id) ON DELETE RESTRICT
    ) STRICT""",
    "CREATE INDEX payment_recovery_order ON payment_recovery_observations(order_id,id)",
    """CREATE TRIGGER payment_recovery_no_update BEFORE UPDATE ON payment_recovery_observations
        BEGIN SELECT RAISE(ABORT,'Recovery observations are immutable'); END""",
    """CREATE TRIGGER payment_recovery_no_delete BEFORE DELETE ON payment_recovery_observations
        BEGIN SELECT RAISE(ABORT,'Recovery observations cannot be deleted'); END""",
)
