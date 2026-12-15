"""Bot-only trial facts and one durable attempt before the native mutation."""

SCHEMA = (
    """CREATE TABLE trial_settings (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        revision INTEGER NOT NULL CHECK(revision>0),
        duration_days INTEGER NOT NULL CHECK(duration_days>0),
        retention_days INTEGER NOT NULL CHECK(retention_days>=0),
        repeat_enabled INTEGER NOT NULL CHECK(repeat_enabled IN (0,1)),
        cooldown_days INTEGER NOT NULL CHECK(cooldown_days>=0)
    ) STRICT""",
    "INSERT INTO trial_settings VALUES(1,1,10,10,0,30)",
    """CREATE TABLE trial_grants (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        telegram_id INTEGER NOT NULL REFERENCES customers(telegram_id) ON DELETE RESTRICT,
        panel_key TEXT NOT NULL,
        phase TEXT NOT NULL CHECK(phase IN ('reserved','started','issued','recovery')),
        target_json TEXT NOT NULL CHECK(json_valid(target_json)),
        source_json TEXT NOT NULL CHECK(json_valid(source_json)),
        client_id INTEGER CHECK(client_id>0),
        created_at INTEGER NOT NULL,
        CHECK((phase='issued' AND client_id IS NOT NULL) OR
              (phase!='issued' AND client_id IS NULL))
    ) STRICT""",
    "CREATE INDEX trial_grant_history ON trial_grants(telegram_id,created_at DESC,id)",
    "CREATE UNIQUE INDEX trial_unresolved ON trial_grants(telegram_id) "
    "WHERE phase IN ('reserved','started','recovery')",
)
