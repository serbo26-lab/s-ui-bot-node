"""Private staged links remain distinct from published public button metadata."""

SCHEMA = (
    """CREATE TABLE information_link_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        action TEXT NOT NULL CHECK(
            action IN ('create','label','url','visibility','remove','up','down')),
        base_revision INTEGER NOT NULL CHECK(base_revision>0),
        target TEXT,
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL CHECK(phase IN ('label','url','preview','saved','cancelled')),
        label TEXT,
        url TEXT,
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        result_key TEXT,
        CHECK((action='create' AND target IS NULL) OR
              (action<>'create' AND target IS NOT NULL)),
        CHECK(phase NOT IN ('preview','saved') OR (label IS NOT NULL AND url IS NOT NULL)),
        CHECK((phase='saved' AND result_key IS NOT NULL AND saved_from_revision>0) OR
              (phase<>'saved' AND result_key IS NULL AND saved_from_revision IS NULL))
    ) STRICT""",
    "CREATE INDEX information_form_expiry ON information_link_forms(phase,expires_at)",
)
