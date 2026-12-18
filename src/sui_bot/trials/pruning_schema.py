"""A local fence shared by trial cleanup and purchase reservations."""

SCHEMA = (
    """CREATE TABLE issued_trial_identity(
        grant_id TEXT PRIMARY KEY REFERENCES trial_grants(id),
        created_at INTEGER NOT NULL CHECK(created_at>0)
    ) STRICT""",
    """CREATE TABLE trial_pruning(
        grant_id TEXT PRIMARY KEY REFERENCES trial_grants(id),
        panel_key TEXT NOT NULL, client_id INTEGER NOT NULL,
        revision TEXT NOT NULL, claimed_at INTEGER NOT NULL,
        UNIQUE(panel_key,client_id)
    ) STRICT""",
)
