"""No process lease can erase an unknown operation's subscription serialization."""

SCHEMA = (
    """CREATE TABLE paid_application_work (
        order_id TEXT PRIMARY KEY REFERENCES paid_application_intents(order_id) ON DELETE RESTRICT,
        action TEXT NOT NULL CHECK(action IN ('send','lookup','review','done')),
        generation INTEGER NOT NULL DEFAULT 0 CHECK(generation>=0),
        lease_token TEXT,
        lease_until INTEGER,
        next_attempt_at INTEGER NOT NULL CHECK(next_attempt_at>=0),
        failure_streak INTEGER NOT NULL DEFAULT 0 CHECK(failure_streak>=0),
        last_code TEXT CHECK(last_code IS NULL OR length(last_code) BETWEEN 1 AND 64),
        FOREIGN KEY(lease_token,order_id)
            REFERENCES paid_application_claims(token,order_id) ON DELETE RESTRICT,
        CHECK((lease_token IS NULL AND lease_until IS NULL) OR
              (lease_token IS NOT NULL AND length(lease_token)=32
               AND lease_until IS NOT NULL AND lease_until>0))
    ) STRICT""",
    """CREATE TABLE paid_application_claims (
        token TEXT PRIMARY KEY CHECK(length(token)=32),
        order_id TEXT NOT NULL REFERENCES paid_application_work(order_id) ON DELETE RESTRICT,
        attempt_id TEXT NOT NULL
            REFERENCES paid_application_attempts(attempt_id) ON DELETE RESTRICT,
        generation INTEGER NOT NULL CHECK(generation>0),
        action TEXT NOT NULL CHECK(action IN ('send','lookup')),
        created_at INTEGER NOT NULL CHECK(created_at>=0),
        lease_until INTEGER NOT NULL CHECK(lease_until>created_at),
        UNIQUE(order_id,generation),
        UNIQUE(token,order_id)
    ) STRICT""",
    """CREATE TABLE paid_application_lanes (
        panel_id TEXT NOT NULL,
        subscription_id TEXT NOT NULL,
        order_id TEXT NOT NULL UNIQUE
            REFERENCES paid_application_intents(order_id) ON DELETE RESTRICT,
        PRIMARY KEY(panel_id,subscription_id)
    ) STRICT""",
    """CREATE TRIGGER paid_application_lane_source BEFORE INSERT ON paid_application_lanes
        WHEN NOT EXISTS(SELECT 1 FROM paid_application_intents i WHERE i.order_id=NEW.order_id
            AND json_extract(i.command_json,'$.panel_id')=NEW.panel_id
            AND json_extract(i.command_json,'$.subscription_id')=NEW.subscription_id)
        BEGIN SELECT RAISE(ABORT,'Subscription lane requires its original application'); END""",
    """CREATE TRIGGER paid_application_lane_no_replace BEFORE INSERT ON paid_application_lanes
        WHEN EXISTS(SELECT 1 FROM paid_application_lanes WHERE order_id=NEW.order_id OR
                    (panel_id=NEW.panel_id AND subscription_id=NEW.subscription_id))
        BEGIN SELECT RAISE(ABORT,'An unresolved subscription lane cannot be replaced'); END""",
    """CREATE TRIGGER paid_application_lane_no_update BEFORE UPDATE ON paid_application_lanes
        BEGIN SELECT RAISE(ABORT,'Subscription lane identity is immutable'); END""",
    """CREATE TRIGGER paid_application_lane_release BEFORE DELETE ON paid_application_lanes
        WHEN NOT EXISTS(SELECT 1 FROM paid_application_commits WHERE order_id=OLD.order_id)
          AND NOT EXISTS(
              SELECT 1 FROM paid_application_decisions d
              JOIN paid_application_attempts a ON a.attempt_id=d.attempt_id
              WHERE a.order_id=OLD.order_id AND d.id=(
                  SELECT MAX(latest.id) FROM paid_application_decisions latest
                  JOIN paid_application_attempts owned ON owned.attempt_id=latest.attempt_id
                  WHERE owned.order_id=OLD.order_id)
                AND json_extract(d.result_json,'$.operation_state')='rejected'
                AND json_extract(d.result_json,'$.attempt.state')='rejected')
        BEGIN SELECT RAISE(ABORT,'Unknown native outcome retains its subscription lane'); END""",
    """CREATE TRIGGER paid_application_claim_source BEFORE INSERT ON paid_application_claims
        WHEN NOT EXISTS(
            SELECT 1 FROM paid_application_work w
            JOIN paid_application_attempts a ON a.order_id=w.order_id
            JOIN paid_application_lanes l ON l.order_id=w.order_id
            WHERE w.order_id=NEW.order_id AND a.attempt_id=NEW.attempt_id
              AND w.action=NEW.action AND NEW.generation=w.generation+1
              AND w.next_attempt_at<=NEW.created_at AND NEW.created_at>=a.created_at
              AND (w.lease_token IS NULL OR w.lease_until<=NEW.created_at))
        BEGIN
            SELECT RAISE(ABORT,'Transport claim requires the due attempt and subscription lane');
        END""",
    """CREATE TRIGGER paid_application_claim_no_replace BEFORE INSERT ON paid_application_claims
        WHEN EXISTS(SELECT 1 FROM paid_application_claims WHERE token=NEW.token
                    OR (order_id=NEW.order_id AND generation=NEW.generation))
        BEGIN SELECT RAISE(ABORT,'Transport claim replacement is forbidden'); END""",
    """CREATE TRIGGER paid_application_claim_no_update BEFORE UPDATE ON paid_application_claims
        BEGIN SELECT RAISE(ABORT,'Transport claim is immutable'); END""",
    """CREATE TRIGGER paid_application_claim_no_delete BEFORE DELETE ON paid_application_claims
        BEGIN SELECT RAISE(ABORT,'Transport claim cannot be discarded'); END""",
    """CREATE TRIGGER paid_application_work_enroll AFTER INSERT ON paid_application_attempts
        BEGIN INSERT INTO paid_application_work(order_id,action,next_attempt_at)
              VALUES(NEW.order_id,'send',NEW.created_at); END""",
    """CREATE TRIGGER paid_application_work_no_replace BEFORE INSERT ON paid_application_work
        WHEN EXISTS(SELECT 1 FROM paid_application_work WHERE order_id=NEW.order_id)
        BEGIN SELECT RAISE(ABORT,'Transport work replacement is forbidden'); END""",
    """CREATE TRIGGER paid_application_work_no_delete BEFORE DELETE ON paid_application_work
        BEGIN SELECT RAISE(ABORT,'Transport work cannot be discarded'); END""",
    """CREATE TRIGGER paid_application_work_guard BEFORE UPDATE ON paid_application_work
        WHEN NEW.order_id!=OLD.order_id OR NEW.generation<OLD.generation
          OR (NEW.action='send' AND (OLD.action!='send' OR NEW.generation!=0))
          OR (NEW.action='done' AND NOT EXISTS(
              SELECT 1 FROM paid_application_commits WHERE order_id=NEW.order_id))
          OR (OLD.action='done' AND NEW.action!='done')
          OR (NEW.lease_token IS NOT NULL AND NOT EXISTS(
              SELECT 1 FROM paid_application_claims c WHERE c.token=NEW.lease_token
                AND c.order_id=NEW.order_id AND c.generation=NEW.generation
                AND c.lease_until=NEW.lease_until AND NEW.action='lookup'))
        BEGIN SELECT RAISE(ABORT,'Transport state cannot rewind or manufacture success'); END""",
)
