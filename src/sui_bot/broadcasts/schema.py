"""Short-lived input and immutable confirmed recipients belong only to bot storage."""

SCHEMA = (
    """CREATE TABLE broadcast_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL CHECK(length(origin_token)=24),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL DEFAULT 'body'
            CHECK(phase IN ('body','buttons','preview','saved','cancelled')),
        audience TEXT NOT NULL DEFAULT 'paid_only'
            CHECK(audience IN ('paid_only','trial_only','paid_or_trial','all_known')),
        body_json TEXT CHECK(body_json IS NULL OR json_valid(body_json)),
        buttons_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(buttons_json)),
        selection_json TEXT CHECK(selection_json IS NULL OR json_valid(selection_json)),
        preview_job TEXT REFERENCES telegram_delivery_jobs(id),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        CHECK(phase NOT IN ('buttons','preview','saved') OR body_json IS NOT NULL),
        CHECK((phase='saved' AND saved_from_revision>0 AND selection_json IS NOT NULL
                AND preview_job IS NOT NULL)
           OR (phase<>'saved' AND saved_from_revision IS NULL))
    ) STRICT""",
    "CREATE INDEX broadcast_actor ON broadcast_forms(actor_id,expires_at)",
    """CREATE TABLE broadcast_recipients (
        form_id TEXT NOT NULL REFERENCES broadcast_forms(id),
        telegram_id INTEGER NOT NULL CHECK(telegram_id>0),
        delivery_job TEXT NOT NULL UNIQUE REFERENCES telegram_delivery_jobs(id),
        PRIMARY KEY(form_id,telegram_id)
    ) STRICT""",
)
