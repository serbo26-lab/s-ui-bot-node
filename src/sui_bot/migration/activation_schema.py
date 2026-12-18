"""Source provenance remains immutable after an offline cutover is approved."""

SCHEMA = (
    """CREATE TABLE historical_reminder_events(
        kind TEXT NOT NULL CHECK(kind IN ('run','delivery')),
        legacy_id INTEGER NOT NULL, observed_at INTEGER NOT NULL,
        digest TEXT NOT NULL,
        record TEXT NOT NULL CHECK(json_valid(record)),
        PRIMARY KEY(kind,legacy_id)
    ) STRICT""",
    *(
        f"""CREATE TRIGGER historical_reminder_events_no_{action}
            BEFORE {action} ON historical_reminder_events
            BEGIN SELECT RAISE(ABORT,'Import proof is immutable'); END"""
        for action in ("update", "delete")
    ),
    """CREATE TABLE migration_activation(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), export_digest TEXT NOT NULL,
        review_digest TEXT NOT NULL, approved_at INTEGER NOT NULL
    ) STRICT""",
)
