"""Bot-only input and confirmation state; native panel schema is untouched."""

SCHEMA = (
    """CREATE TABLE direct_message_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL CHECK(length(origin_token)=24),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL DEFAULT 'recipient'
            CHECK(phase IN ('recipient','choose','body','preview','saved','cancelled')),
        query TEXT,
        recipient_id INTEGER CHECK(recipient_id IS NULL OR recipient_id>0),
        recipient_username TEXT,
        body_text TEXT NOT NULL DEFAULT '',
        entities_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(entities_json)),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        delivery_job TEXT UNIQUE REFERENCES telegram_delivery_jobs(id) ON DELETE RESTRICT,
        CHECK(phase NOT IN ('body','preview','saved') OR recipient_id IS NOT NULL),
        CHECK((phase='saved' AND delivery_job IS NOT NULL
                AND saved_from_revision IS NOT NULL AND saved_from_revision>0)
           OR (phase<>'saved' AND delivery_job IS NULL AND saved_from_revision IS NULL))
    ) STRICT""",
    "CREATE INDEX direct_message_actor ON direct_message_forms(actor_id,expires_at)",
)
