"""Delivery receipts survive restart without asserting exactly-once Telegram sends."""

SCHEMA = (
    """CREATE TABLE telegram_delivery_jobs (
        id TEXT PRIMARY KEY,
        scope TEXT NOT NULL,
        reference TEXT NOT NULL,
        recipient_id INTEGER NOT NULL CHECK(recipient_id>0),
        request_hash TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        UNIQUE(scope,reference)
    )""",
    """CREATE TABLE telegram_delivery_steps (
        job_id TEXT NOT NULL REFERENCES telegram_delivery_jobs(id),
        ordinal INTEGER NOT NULL CHECK(ordinal>=0),
        request_name TEXT NOT NULL,
        request_json TEXT NOT NULL CHECK(json_valid(request_json)),
        phase TEXT NOT NULL DEFAULT 'ready'
            CHECK(phase IN ('ready','inflight','done','failed','ambiguous')),
        not_before INTEGER NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts>=0),
        lease TEXT,
        lease_until INTEGER,
        result_message_id INTEGER CHECK(result_message_id>0),
        outcome_code TEXT,
        PRIMARY KEY(job_id,ordinal),
        CHECK((phase='inflight' AND lease IS NOT NULL AND lease_until IS NOT NULL)
           OR (phase<>'inflight' AND lease IS NULL AND lease_until IS NULL)),
        CHECK((phase='done' AND result_message_id IS NOT NULL)
           OR (phase<>'done' AND result_message_id IS NULL))
    )""",
    "CREATE INDEX telegram_delivery_due ON telegram_delivery_steps(phase,not_before,lease_until)",
)
