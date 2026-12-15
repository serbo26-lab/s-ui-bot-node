"""Checked native proof cannot be manufactured by changing mutable queue state."""

SCHEMA = (
    """CREATE VIEW paid_application_financial_conflicts AS
        SELECT r.order_id,r.evidence_json,r.evidence_hash FROM payment_recovery_observations r
        JOIN payment_receipts p ON p.order_id=r.order_id
        WHERE r.observed_at>=p.verified_at
          AND json_extract(r.evidence_json,'$.provider_status')!='CONFIRMED'
        UNION ALL
        SELECT r.order_id,r.evidence_json,r.evidence_hash FROM platega_reconciliation_reads r
        JOIN payment_receipts p ON p.order_id=r.order_id
        WHERE r.code='matched' AND r.observed_at>=p.verified_at
          AND json_extract(r.evidence_json,'$.provider_status')!='CONFIRMED'""",
    """CREATE TABLE paid_application_decisions (
        id INTEGER PRIMARY KEY,
        attempt_id TEXT NOT NULL
            REFERENCES paid_application_attempts(attempt_id) ON DELETE RESTRICT,
        result_json TEXT NOT NULL CHECK(json_valid(result_json)),
        result_hash TEXT NOT NULL CHECK(length(result_hash)=64),
        observed_at INTEGER NOT NULL CHECK(observed_at>=0),
        UNIQUE(attempt_id,result_hash)
    ) STRICT""",
    """CREATE TRIGGER paid_application_decision_source BEFORE INSERT ON paid_application_decisions
        WHEN NOT EXISTS (
            SELECT 1 FROM paid_application_attempts a
            JOIN paid_application_intents i ON i.order_id=a.order_id
            WHERE a.attempt_id=NEW.attempt_id AND NEW.observed_at>=a.created_at
              AND json_extract(NEW.result_json,'$.contract_version')='1'
              AND json_extract(NEW.result_json,'$.panel_id')=
                  json_extract(i.command_json,'$.panel_id')
              AND json_extract(NEW.result_json,'$.operation_id')=i.order_id
              AND json_extract(NEW.result_json,'$.order_ref')=i.order_id
              AND json_extract(NEW.result_json,'$.customer_ref')=i.customer_ref
              AND json_extract(NEW.result_json,'$.subscription_id')=
                  json_extract(i.command_json,'$.subscription_id')
              AND json_extract(NEW.result_json,'$.kind')='renew'
              AND json_extract(NEW.result_json,'$.command_hash')=i.command_hash
              AND json_extract(NEW.result_json,'$.attempt.attempt_id')=a.attempt_id
              AND json_extract(NEW.result_json,'$.attempt.request_hash')=a.request_hash
              AND json_extract(NEW.result_json,'$.attempt.sequence')=1
              AND (json_extract(NEW.result_json,'$.attempt.state')='rejected' OR
                   json_extract(NEW.result_json,'$.attempt.before_revision')=a.expected_revision)
        ) BEGIN SELECT RAISE(ABORT,'Native decision must match its durable paid attempt'); END""",
    """CREATE TRIGGER paid_application_decision_no_replace
        BEFORE INSERT ON paid_application_decisions
        WHEN EXISTS(SELECT 1 FROM paid_application_decisions WHERE id=NEW.id OR
                    (attempt_id=NEW.attempt_id AND result_hash=NEW.result_hash))
        BEGIN SELECT RAISE(ABORT,'Native decision replacement is forbidden'); END""",
    """CREATE TRIGGER paid_application_decision_no_update
        BEFORE UPDATE ON paid_application_decisions
        BEGIN SELECT RAISE(ABORT,'Native decision is immutable'); END""",
    """CREATE TRIGGER paid_application_decision_no_delete
        BEFORE DELETE ON paid_application_decisions
        BEGIN SELECT RAISE(ABORT,'Native decision cannot be discarded'); END""",
    """CREATE TABLE paid_application_commits (
        order_id TEXT PRIMARY KEY REFERENCES paid_application_intents(order_id) ON DELETE RESTRICT,
        decision_id INTEGER NOT NULL UNIQUE
            REFERENCES paid_application_decisions(id) ON DELETE RESTRICT
    ) STRICT""",
    """CREATE TRIGGER paid_application_commit_source BEFORE INSERT ON paid_application_commits
        WHEN NOT EXISTS (
            SELECT 1 FROM paid_application_decisions d
            JOIN paid_application_attempts a ON a.attempt_id=d.attempt_id
            WHERE d.id=NEW.decision_id AND a.order_id=NEW.order_id
              AND json_extract(d.result_json,'$.operation_state')='committed'
              AND json_extract(d.result_json,'$.attempt.state')='committed'
              AND json_type(d.result_json,'$.effect')='object'
              AND json_extract(d.result_json,'$.effect.before.revision')=a.expected_revision
              AND json_extract(d.result_json,'$.effect.after.revision')=
                  json_extract(d.result_json,'$.attempt.after_revision')
              AND json_extract(d.result_json,'$.effect.committed_at')=
                  json_extract(d.result_json,'$.attempt.created_at')
        ) BEGIN SELECT RAISE(ABORT,'Settlement requires a checked committed attempt'); END""",
    """CREATE TRIGGER paid_application_commit_no_replace BEFORE INSERT ON paid_application_commits
        WHEN EXISTS(SELECT 1 FROM paid_application_commits WHERE order_id=NEW.order_id
                    OR decision_id=NEW.decision_id)
        BEGIN SELECT RAISE(ABORT,'Native commitment replacement is forbidden'); END""",
    """CREATE TRIGGER paid_application_commit_no_update BEFORE UPDATE ON paid_application_commits
        BEGIN SELECT RAISE(ABORT,'Native commitment is immutable'); END""",
    """CREATE TRIGGER paid_application_commit_no_delete BEFORE DELETE ON paid_application_commits
        BEGIN SELECT RAISE(ABORT,'Native commitment cannot be discarded'); END""",
    """CREATE TABLE paid_application_settlements (
        order_id TEXT PRIMARY KEY REFERENCES paid_application_commits(order_id) ON DELETE RESTRICT,
        settled_at INTEGER NOT NULL CHECK(settled_at>=0)
    ) STRICT""",
    """CREATE TRIGGER paid_application_settlement_source
        BEFORE INSERT ON paid_application_settlements
        WHEN NOT EXISTS (
            SELECT 1 FROM paid_application_commits c
            JOIN paid_application_decisions d ON d.id=c.decision_id
            WHERE c.order_id=NEW.order_id AND NEW.settled_at>=d.observed_at
        ) OR EXISTS (SELECT 1 FROM paid_application_financial_conflicts
                     WHERE order_id=NEW.order_id)
        BEGIN SELECT RAISE(ABORT,'Paid settlement requires checked money and native proof'); END""",
    """CREATE TRIGGER paid_application_settlement_no_replace
        BEFORE INSERT ON paid_application_settlements
        WHEN EXISTS(SELECT 1 FROM paid_application_settlements WHERE order_id=NEW.order_id)
        BEGIN SELECT RAISE(ABORT,'Paid settlement replacement is forbidden'); END""",
    """CREATE TRIGGER paid_application_settlement_no_update
        BEFORE UPDATE ON paid_application_settlements
        BEGIN SELECT RAISE(ABORT,'Paid settlement is immutable'); END""",
    """CREATE TRIGGER paid_application_settlement_no_delete
        BEFORE DELETE ON paid_application_settlements
        BEGIN SELECT RAISE(ABORT,'Paid settlement cannot be discarded'); END""",
    """CREATE TRIGGER paid_application_settlement_release
        AFTER INSERT ON paid_application_settlements
        BEGIN DELETE FROM commercial_order_holds
              WHERE order_id=NEW.order_id AND customer_ref=(
                  SELECT customer_ref FROM commercial_orders WHERE id=NEW.order_id); END""",
)
