"""Offline checkpoint, not a second order processor or live authorization registry."""

SCHEMA = (
    """CREATE TABLE migration_checkpoint(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), digest TEXT NOT NULL,
        source_schema TEXT NOT NULL, archive_digest TEXT NOT NULL, report TEXT NOT NULL
        CHECK(json_valid(report))
    ) STRICT""",
    """CREATE TABLE historical_orders(
        id TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES customers(telegram_id),
        created_at INTEGER NOT NULL, provider TEXT NOT NULL, transaction_key TEXT,
        record TEXT NOT NULL CHECK(json_valid(record)), unresolved INTEGER NOT NULL,
        UNIQUE(provider,transaction_key)
    ) STRICT""",
    "CREATE INDEX historical_owner ON historical_orders(owner,created_at)",
    """CREATE TABLE historical_reminder_marks(
        reference TEXT PRIMARY KEY, observed_at INTEGER NOT NULL, outcome TEXT NOT NULL,
        evidence TEXT NOT NULL CHECK(json_valid(evidence))
    ) STRICT""",
    *(
        f"""CREATE TRIGGER {table}_no_{command} BEFORE {command} ON {table}
        BEGIN SELECT RAISE(ABORT,'Import proof is immutable'); END"""
        for table in ("historical_orders", "historical_reminder_marks", "migration_checkpoint")
        for command in ("update", "delete")
    ),
)
