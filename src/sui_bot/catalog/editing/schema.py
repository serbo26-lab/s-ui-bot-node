"""Candidate metadata-edit forms, separate from actual catalog draft values."""

SCHEMA = (
    """CREATE TABLE catalog_edit_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        selected TEXT NOT NULL CHECK(selected IN ('new','title','description')),
        offer_key TEXT,
        base_revision INTEGER,
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL DEFAULT 'input' CHECK(phase IN ('input','preview','saved','cancelled')),
        value_text TEXT NOT NULL,
        entities_json TEXT NOT NULL CHECK(json_valid(entities_json)),
        expires_at INTEGER NOT NULL,
        result_key TEXT,
        saved_from_revision INTEGER,
        CHECK((selected='new' AND offer_key IS NULL AND base_revision IS NULL) OR
              (selected<>'new' AND offer_key IS NOT NULL AND base_revision>0)),
        CHECK((phase='saved' AND result_key IS NOT NULL AND saved_from_revision>0) OR
              (phase<>'saved' AND result_key IS NULL AND saved_from_revision IS NULL))
    ) STRICT""",
    "CREATE INDEX catalog_edit_expiry ON catalog_edit_forms(phase,expires_at)",
)
