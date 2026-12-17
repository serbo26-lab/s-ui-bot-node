"""A single desired binding and resumable client-specific observations in bot SQL."""

SCHEMA = (
    """CREATE TABLE binding_transfers(
        id TEXT PRIMARY KEY, actor INTEGER NOT NULL, approved_at INTEGER NOT NULL,
        panel_key TEXT NOT NULL, offer_key TEXT NOT NULL, revision INTEGER NOT NULL,
        old_group TEXT NOT NULL,new_group TEXT NOT NULL,group_hash TEXT NOT NULL,
        UNIQUE(offer_key,revision)
    ) STRICT""",
    """CREATE TABLE access_maintenance(
        id INTEGER PRIMARY KEY, panel_key TEXT NOT NULL, client_id INTEGER NOT NULL,
        source_hash TEXT NOT NULL, transfer_id TEXT REFERENCES binding_transfers(id),
        grant_id TEXT REFERENCES trial_grants(id), basis_hash TEXT,
        phase TEXT NOT NULL CHECK(phase IN ('pending','claimed','review','done','superseded')),
        target TEXT CHECK(target IS NULL OR json_valid(target)),
        CHECK((transfer_id IS NULL)!=(grant_id IS NULL)),
        UNIQUE(transfer_id,client_id)
    ) STRICT""",
    """CREATE UNIQUE INDEX one_maintenance ON access_maintenance(panel_key,client_id)
       WHERE phase IN ('pending','claimed','review')""",
    """CREATE INDEX maintenance_work ON access_maintenance(panel_key,phase,id)""",
)
