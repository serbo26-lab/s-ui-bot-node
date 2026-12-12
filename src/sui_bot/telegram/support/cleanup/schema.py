"""Preserve complete presentation evidence before queuing any original-input delete."""

SCHEMA = (
    "ALTER TABLE support_presentations ADD COLUMN accessible_json TEXT NOT NULL DEFAULT '[]' "
    "CHECK(json_valid(accessible_json))",
    "ALTER TABLE support_presentations ADD COLUMN subject_hash TEXT",
    """CREATE TABLE support_input_cleanup (
        source_id INTEGER PRIMARY KEY REFERENCES support_original_sources(id),
        proof_token TEXT NOT NULL REFERENCES support_presentations(view_token),
        job_id TEXT NOT NULL UNIQUE REFERENCES telegram_delivery_jobs(id)
    )""",
)
