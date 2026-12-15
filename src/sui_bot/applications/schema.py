"""Immutable paid intention and initial attempt; no worker starts on migration."""

from sui_bot.applications.dispatch_schema import SCHEMA as DISPATCH_SCHEMA
from sui_bot.applications.outcome_schema import SCHEMA as OUTCOME_SCHEMA
from sui_bot.orders.settlement_admission_schema import SCHEMA as ADMISSION_SCHEMA

SCHEMA = (
    (
        """CREATE TABLE paid_application_intents (
        order_id TEXT PRIMARY KEY REFERENCES paid_order_obligations(order_id) ON DELETE RESTRICT,
        customer_ref TEXT NOT NULL REFERENCES customers(customer_ref) ON DELETE RESTRICT,
        snapshot_hash TEXT NOT NULL CHECK(length(snapshot_hash)=64),
        command_json TEXT NOT NULL CHECK(json_valid(command_json)),
        command_hash TEXT NOT NULL CHECK(length(command_hash)=64),
        created_at INTEGER NOT NULL CHECK(created_at>=0)
    ) STRICT""",
        """CREATE TRIGGER paid_application_intent_source BEFORE INSERT ON paid_application_intents
        WHEN NOT EXISTS (
            SELECT 1 FROM commercial_orders o
            JOIN payment_receipts p ON p.order_id=o.id
            JOIN paid_order_obligations b ON b.order_id=o.id AND b.operation_id=o.id
            WHERE o.id=NEW.order_id AND o.customer_ref=NEW.customer_ref
              AND o.snapshot_hash=NEW.snapshot_hash AND o.kind='renew'
              AND NEW.created_at>=p.verified_at
              AND json_extract(NEW.command_json,'$.contract_version')='1'
              AND json_extract(NEW.command_json,'$.kind')='renew'
              AND json_extract(NEW.command_json,'$.operation_id')=o.id
              AND json_extract(NEW.command_json,'$.order_ref')=o.id
              AND json_extract(NEW.command_json,'$.customer_ref')=o.customer_ref
              AND json_extract(NEW.command_json,'$.panel_id')=
                  json_extract(o.snapshot_json,'$.panel_id')
              AND json_extract(NEW.command_json,'$.subscription_id')=
                  json_extract(o.snapshot_json,'$.subscription_id')
              AND json_extract(NEW.command_json,'$.access_profile_id')=
                  json_extract(o.snapshot_json,'$.profile_id')
              AND json_extract(NEW.command_json,'$.renew.days')=
                  json_extract(o.snapshot_json,'$.terms.days')
              AND json_extract(NEW.command_json,'$.renew.quota_bytes') IS
                  json_extract(o.snapshot_json,'$.terms.quota_bytes')
              AND json_extract(NEW.command_json,'$.renew.auto_reset')=
                  json_extract(o.snapshot_json,'$.terms.auto_reset')
              AND json_extract(NEW.command_json,'$.renew.reset_days') IS
                  json_extract(o.snapshot_json,'$.terms.reset_days')
              AND json_extract(NEW.command_json,'$.renew.traffic_action')=CASE
                WHEN json_extract(o.snapshot_json,'$.terms.quota_bytes') IS NULL THEN 'unlimited'
                WHEN json_extract(o.snapshot_json,'$.terms.auto_reset')=1 THEN 'restart_cycle'
                ELSE 'add_quota' END
        ) BEGIN
            SELECT RAISE(ABORT,'Paid application must retain verified purchased conditions');
        END""",
        """CREATE TRIGGER paid_application_intent_no_replace
        BEFORE INSERT ON paid_application_intents
        WHEN EXISTS(SELECT 1 FROM paid_application_intents WHERE order_id=NEW.order_id)
        BEGIN SELECT RAISE(ABORT,'Application intention replacement is forbidden'); END""",
        """CREATE TRIGGER paid_application_intent_no_update
        BEFORE UPDATE ON paid_application_intents
        BEGIN SELECT RAISE(ABORT,'Application intention is immutable'); END""",
        """CREATE TRIGGER paid_application_intent_no_delete
        BEFORE DELETE ON paid_application_intents
        BEGIN SELECT RAISE(ABORT,'Application intention cannot be discarded'); END""",
        """CREATE TABLE paid_application_attempts (
        attempt_id TEXT PRIMARY KEY CHECK(length(attempt_id)=32),
        order_id TEXT NOT NULL UNIQUE
            REFERENCES paid_application_intents(order_id) ON DELETE RESTRICT,
        request_json TEXT NOT NULL CHECK(json_valid(request_json)),
        request_hash TEXT NOT NULL CHECK(length(request_hash)=64),
        expected_revision INTEGER NOT NULL CHECK(expected_revision>0),
        profile_revision INTEGER NOT NULL CHECK(profile_revision>0),
        created_at INTEGER NOT NULL CHECK(created_at>=0)
    ) STRICT""",
        """CREATE TRIGGER paid_application_attempt_source BEFORE INSERT ON paid_application_attempts
        WHEN NOT EXISTS (
            SELECT 1 FROM paid_application_intents i
            JOIN commercial_orders o ON o.id=i.order_id
            WHERE i.order_id=NEW.order_id AND NEW.created_at=i.created_at
              AND json_extract(NEW.request_json,'$.command')=i.command_json
              AND json_extract(NEW.request_json,'$.execution.attempt_id')=NEW.attempt_id
              AND json_extract(NEW.request_json,'$.execution.previous_attempt_id') IS NULL
              AND json_extract(NEW.request_json,'$.execution.expected_revision')=
                  NEW.expected_revision
              AND json_extract(NEW.request_json,'$.execution.profile_revision')=NEW.profile_revision
              AND NEW.expected_revision=json_extract(o.snapshot_json,'$.subscription_revision')
              AND NEW.profile_revision=json_extract(o.snapshot_json,'$.profile_revision')
        ) BEGIN
            SELECT RAISE(ABORT,'Initial application attempt requires its original quote fence');
        END""",
        """CREATE TRIGGER paid_application_attempt_no_replace
        BEFORE INSERT ON paid_application_attempts
        WHEN EXISTS(SELECT 1 FROM paid_application_attempts
                    WHERE attempt_id=NEW.attempt_id OR order_id=NEW.order_id)
        BEGIN SELECT RAISE(ABORT,'Application attempt replacement is forbidden'); END""",
        """CREATE TRIGGER paid_application_attempt_no_update
        BEFORE UPDATE ON paid_application_attempts
        BEGIN SELECT RAISE(ABORT,'Application attempt is immutable'); END""",
        """CREATE TRIGGER paid_application_attempt_no_delete
        BEFORE DELETE ON paid_application_attempts
        BEGIN SELECT RAISE(ABORT,'Application attempt cannot be discarded'); END""",
    )
    + OUTCOME_SCHEMA
    + DISPATCH_SCHEMA
    + ADMISSION_SCHEMA
)
