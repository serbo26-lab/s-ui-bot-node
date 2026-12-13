"""Candidate text edit sessions; published content stays in the existing SQL registry."""

SCHEMA = (
    """CREATE TABLE content_edit_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        content_key TEXT NOT NULL REFERENCES content(key) ON DELETE RESTRICT,
        base_revision INTEGER NOT NULL CHECK(base_revision>0),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL DEFAULT 'input' CHECK(phase IN ('input','preview','saved','cancelled')),
        value_text TEXT NOT NULL,
        entities_json TEXT NOT NULL CHECK(json_valid(entities_json)),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        CHECK((phase='saved' AND saved_from_revision IS NOT NULL AND saved_from_revision>0)
              OR (phase<>'saved' AND saved_from_revision IS NULL))
    ) STRICT""",
    "CREATE INDEX content_edit_expiry ON content_edit_forms(phase,expires_at)",
)
