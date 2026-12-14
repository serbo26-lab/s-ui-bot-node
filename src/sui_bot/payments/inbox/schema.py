"""Immutable callbacks and monotonically versioned independent reconciliation work."""

SCHEMA = (
    """CREATE TABLE platega_callback_events (
        id INTEGER PRIMARY KEY,
        merchant_id TEXT NOT NULL CHECK(length(merchant_id)=36),
        subject_id TEXT NOT NULL CHECK(length(subject_id)=36),
        kind TEXT NOT NULL CHECK(kind IN ('transaction','subscription')),
        event_json TEXT NOT NULL CHECK(json_valid(event_json)),
        event_hash TEXT NOT NULL CHECK(length(event_hash)=64),
        received_at INTEGER NOT NULL,
        UNIQUE(merchant_id,event_hash),
        UNIQUE(id,merchant_id,subject_id)
    ) STRICT""",
    """CREATE TABLE platega_reconciliation_signals (
        merchant_id TEXT NOT NULL,
        transaction_id TEXT NOT NULL,
        requested_generation INTEGER NOT NULL CHECK(requested_generation>0),
        completed_generation INTEGER NOT NULL DEFAULT 0
            CHECK(completed_generation>=0 AND completed_generation<=requested_generation),
        requested_at INTEGER NOT NULL,
        latest_event_id INTEGER NOT NULL,
        PRIMARY KEY(merchant_id,transaction_id),
        FOREIGN KEY(latest_event_id,merchant_id,transaction_id)
            REFERENCES platega_callback_events(id,merchant_id,subject_id) ON DELETE RESTRICT
    ) STRICT""",
    """CREATE INDEX platega_reconciliation_pending
        ON platega_reconciliation_signals(requested_at,merchant_id,transaction_id)
        WHERE completed_generation<requested_generation""",
    """CREATE TRIGGER platega_callback_no_update BEFORE UPDATE ON platega_callback_events
        BEGIN SELECT RAISE(ABORT,'Callback events are immutable'); END""",
    """CREATE TRIGGER platega_callback_no_delete BEFORE DELETE ON platega_callback_events
        BEGIN SELECT RAISE(ABORT,'Callback events cannot be deleted'); END""",
    """CREATE TRIGGER platega_signal_guard BEFORE UPDATE ON platega_reconciliation_signals
        WHEN NEW.merchant_id IS NOT OLD.merchant_id
          OR NEW.transaction_id IS NOT OLD.transaction_id
          OR NEW.requested_generation<OLD.requested_generation
          OR NEW.completed_generation<OLD.completed_generation
          OR NEW.requested_at<OLD.requested_at
        BEGIN SELECT RAISE(ABORT,'Reconciliation signals cannot move backwards'); END""",
    """CREATE TRIGGER platega_signal_no_delete BEFORE DELETE ON platega_reconciliation_signals
        BEGIN SELECT RAISE(ABORT,'Reconciliation signal history cannot be deleted'); END""",
)
