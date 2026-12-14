"""Generalize the callback queue and atomically enroll known provider references."""

from sui_bot.payments.inbox.schema import SCHEMA as INBOX_SCHEMA

SCHEMA = (
    "DROP INDEX platega_reconciliation_pending",
    "DROP TRIGGER platega_signal_guard",
    "DROP TRIGGER platega_signal_no_delete",
    """CREATE TABLE platega_reconciliation_signals_next (
        merchant_id TEXT NOT NULL,
        transaction_id TEXT NOT NULL,
        requested_generation INTEGER NOT NULL CHECK(requested_generation>0),
        completed_generation INTEGER NOT NULL DEFAULT 0
            CHECK(completed_generation>=0 AND completed_generation<=requested_generation),
        requested_at INTEGER NOT NULL,
        latest_event_id INTEGER,
        next_attempt_at INTEGER NOT NULL DEFAULT 0,
        lease_token TEXT CHECK(lease_token IS NULL OR length(lease_token)=32),
        lease_generation INTEGER
            CHECK(lease_generation>0 AND lease_generation<=requested_generation),
        lease_until INTEGER,
        attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(attempt_count>=0),
        failure_streak INTEGER NOT NULL DEFAULT 0 CHECK(failure_streak>=0),
        last_code TEXT CHECK(last_code IS NULL OR length(last_code) BETWEEN 1 AND 64),
        last_finished_at INTEGER,
        PRIMARY KEY(merchant_id,transaction_id),
        FOREIGN KEY(latest_event_id,merchant_id,transaction_id)
            REFERENCES platega_callback_events(id,merchant_id,subject_id) ON DELETE RESTRICT,
        CHECK((lease_token IS NULL AND lease_generation IS NULL AND lease_until IS NULL) OR
              (lease_token IS NOT NULL AND lease_generation IS NOT NULL
                AND lease_until IS NOT NULL))
    ) STRICT""",
    """INSERT INTO platega_reconciliation_signals_next(merchant_id,transaction_id,
        requested_generation,completed_generation,requested_at,latest_event_id,next_attempt_at)
        SELECT merchant_id,transaction_id,requested_generation,completed_generation,
            requested_at,latest_event_id,requested_at FROM platega_reconciliation_signals""",
    "DROP TABLE platega_reconciliation_signals",
    "ALTER TABLE platega_reconciliation_signals_next RENAME TO platega_reconciliation_signals",
    """CREATE INDEX platega_reconciliation_due
        ON platega_reconciliation_signals(merchant_id,next_attempt_at,transaction_id)""",
    *INBOX_SCHEMA[-2:],
    """CREATE TABLE platega_reconciliation_reads (
        sequence INTEGER PRIMARY KEY,
        id TEXT NOT NULL UNIQUE CHECK(length(id)=32),
        merchant_id TEXT NOT NULL,
        transaction_id TEXT NOT NULL,
        generation INTEGER NOT NULL CHECK(generation>0),
        code TEXT NOT NULL CHECK(length(code) BETWEEN 1 AND 64),
        order_id TEXT,
        evidence_json TEXT CHECK(evidence_json IS NULL OR json_valid(evidence_json)),
        evidence_hash TEXT CHECK(evidence_hash IS NULL OR length(evidence_hash)=64),
        observed_at INTEGER NOT NULL,
        FOREIGN KEY(merchant_id,transaction_id)
            REFERENCES platega_reconciliation_signals(merchant_id,transaction_id)
                ON DELETE RESTRICT,
        FOREIGN KEY(order_id,transaction_id)
            REFERENCES payment_references(order_id,transaction_id) ON DELETE RESTRICT,
        CHECK((code='matched' AND order_id IS NOT NULL AND evidence_json IS NOT NULL
                AND evidence_hash IS NOT NULL) OR
              (code!='matched' AND order_id IS NULL AND evidence_json IS NULL
                AND evidence_hash IS NULL))
    ) STRICT""",
    """CREATE INDEX platega_reconciliation_read_history
        ON platega_reconciliation_reads(merchant_id,transaction_id,observed_at,id)""",
    """CREATE TRIGGER platega_read_no_update BEFORE UPDATE ON platega_reconciliation_reads
        BEGIN SELECT RAISE(ABORT,'Provider read evidence is immutable'); END""",
    """CREATE TRIGGER platega_read_no_delete BEFORE DELETE ON platega_reconciliation_reads
        BEGIN SELECT RAISE(ABORT,'Provider read evidence cannot be deleted'); END""",
    """INSERT INTO platega_reconciliation_signals(merchant_id,transaction_id,
            requested_generation,requested_at,next_attempt_at)
        SELECT merchant_id,transaction_id,1,created_at,created_at FROM payment_references WHERE 1
        ON CONFLICT(merchant_id,transaction_id) DO NOTHING""",
    """CREATE TRIGGER payment_reference_monitor AFTER INSERT ON payment_references
        BEGIN
            INSERT INTO platega_reconciliation_signals(merchant_id,transaction_id,
                requested_generation,requested_at,next_attempt_at)
            VALUES(NEW.merchant_id,NEW.transaction_id,1,NEW.created_at,NEW.created_at)
            ON CONFLICT(merchant_id,transaction_id) DO NOTHING;
        END""",
)
