"""Append bot-owned completion facts without changing applied migration 38."""

SCHEMA = (
    "ALTER TABLE trial_grants ADD COLUMN sequence INTEGER NOT NULL DEFAULT 0 CHECK(sequence>=0)",
    "UPDATE trial_grants SET sequence=rowid",
    "CREATE UNIQUE INDEX trial_grant_sequence ON trial_grants(sequence)",
    "DROP INDEX trial_grant_history",
    "CREATE INDEX trial_grant_latest ON trial_grants(telegram_id,sequence DESC)",
    "CREATE INDEX trial_observation_page ON trial_grants(panel_key,phase,sequence)",
    """CREATE TABLE trial_endings (
        grant_id TEXT PRIMARY KEY REFERENCES trial_grants(id) ON DELETE RESTRICT,
        finished_at INTEGER NOT NULL,
        observed_at INTEGER NOT NULL CHECK(observed_at>=finished_at),
        reason TEXT NOT NULL CHECK(reason IN ('expiry','native_absence','paid_observed'))
    ) STRICT""",
)
