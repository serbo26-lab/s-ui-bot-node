"""Pending bot-owned metadata schema; not registered or applied on import."""

SCHEMA = (
    """CREATE TABLE external_source_settings (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        revision INTEGER NOT NULL CHECK(revision>0)
    ) STRICT""",
    "INSERT INTO external_source_settings VALUES(1,1)",
    """CREATE TABLE external_sources (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        revision INTEGER NOT NULL CHECK(revision>0),
        definition_json TEXT CHECK(definition_json IS NULL OR json_valid(definition_json)),
        deleted INTEGER NOT NULL CHECK(deleted IN (0,1)),
        checked_at INTEGER,
        check_ok INTEGER CHECK(check_ok IN (0,1)),
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        CHECK((deleted=0 AND definition_json IS NOT NULL) OR
              (deleted=1 AND definition_json IS NULL)),
        CHECK((checked_at IS NULL AND check_ok IS NULL) OR
              (checked_at IS NOT NULL AND check_ok IS NOT NULL))
    ) STRICT""",
    "CREATE INDEX external_source_live ON external_sources(deleted,id)",
)
