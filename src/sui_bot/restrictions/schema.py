"""Bot-only immutable changes; customer identities are not copied into a second registry."""

SCHEMA = (
    """CREATE TABLE customer_restrictions (
        revision INTEGER PRIMARY KEY AUTOINCREMENT,
        command_id TEXT NOT NULL UNIQUE CHECK(length(command_id)=32),
        telegram_id INTEGER NOT NULL REFERENCES customers(telegram_id) ON DELETE RESTRICT,
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        blocked INTEGER NOT NULL CHECK(blocked IN (0,1)),
        reason TEXT NOT NULL CHECK(length(reason)<=2048 AND (blocked=0 OR length(reason)>0)),
        created_at INTEGER NOT NULL
    ) STRICT""",
    "CREATE INDEX customer_restriction_history ON customer_restrictions(telegram_id,revision DESC)",
)
