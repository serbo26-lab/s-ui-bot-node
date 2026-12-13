"""Candidate draft mapping and explicit-selection receipt; no technical writes."""

SCHEMA = (
    """CREATE TABLE catalog_group_bindings (
        offer_key TEXT PRIMARY KEY REFERENCES catalog_offers(key) ON DELETE RESTRICT,
        panel_id TEXT NOT NULL CHECK(length(panel_id) BETWEEN 1 AND 128),
        profile_id TEXT NOT NULL CHECK(length(profile_id) BETWEEN 1 AND 128),
        profile_revision INTEGER NOT NULL CHECK(profile_revision>0),
        verified_at INTEGER NOT NULL
    ) STRICT""",
    """CREATE TABLE catalog_binding_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        offer_key TEXT NOT NULL,
        base_revision INTEGER NOT NULL CHECK(base_revision>0),
        panel_id TEXT NOT NULL CHECK(length(panel_id) BETWEEN 1 AND 128),
        profile_json TEXT NOT NULL CHECK(json_valid(profile_json)),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL DEFAULT 'preview' CHECK(phase IN ('preview','saved','cancelled')),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        CHECK((phase='saved' AND saved_from_revision IS NOT NULL AND saved_from_revision>0) OR
              (phase<>'saved' AND saved_from_revision IS NULL))
    ) STRICT""",
    "CREATE INDEX catalog_binding_expiry ON catalog_binding_forms(phase,expires_at)",
)
