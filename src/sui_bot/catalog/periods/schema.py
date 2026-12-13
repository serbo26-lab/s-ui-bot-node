"""Candidate period staging; catalog references are logical, not usage foreign keys."""

SCHEMA = (
    """CREATE TABLE catalog_period_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        offer_key TEXT NOT NULL,
        period_key TEXT NOT NULL,
        base_revision INTEGER NOT NULL CHECK(base_revision>0),
        creating INTEGER NOT NULL CHECK(creating IN (0,1)),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL DEFAULT 'editing' CHECK(phase IN ('editing','saved','cancelled')),
        selected TEXT CHECK(selected IN ('days','price','quota','reset_days')),
        values_json TEXT NOT NULL CHECK(json_valid(values_json)),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        CHECK((phase='saved' AND selected IS NULL AND saved_from_revision IS NOT NULL
               AND saved_from_revision>0) OR
              (phase<>'saved' AND saved_from_revision IS NULL))
    ) STRICT""",
    "CREATE INDEX catalog_period_form_expiry ON catalog_period_forms(phase,expires_at)",
)
