"""Bot-only native selection; historical migration 20 and its rows remain intact."""

SCHEMA = (
    """CREATE TABLE catalog_native_group_bindings (
        offer_key TEXT PRIMARY KEY REFERENCES catalog_offers(key) ON DELETE RESTRICT,
        panel_key TEXT NOT NULL CHECK(length(panel_key) BETWEEN 1 AND 128),
        group_name TEXT NOT NULL CHECK(length(group_name)>0),
        group_fingerprint TEXT NOT NULL CHECK(length(group_fingerprint)=64),
        verified_at INTEGER NOT NULL
    ) STRICT""",
    """CREATE TABLE catalog_native_binding_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        offer_key TEXT NOT NULL,
        base_revision INTEGER NOT NULL CHECK(base_revision>0),
        panel_key TEXT NOT NULL CHECK(length(panel_key) BETWEEN 1 AND 128),
        group_json TEXT NOT NULL CHECK(json_valid(group_json)),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL DEFAULT 'preview' CHECK(phase IN ('preview','saved','cancelled')),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        CHECK((phase='saved' AND saved_from_revision IS NOT NULL AND saved_from_revision>0) OR
              (phase<>'saved' AND saved_from_revision IS NULL))
    ) STRICT""",
    "CREATE INDEX catalog_native_binding_expiry ON catalog_native_binding_forms(phase,expires_at)",
)
