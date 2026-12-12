"""Drafts retain their own target and preview revision; they never follow a newer draft."""

SCHEMA = (
    """CREATE TABLE faq_edit_drafts (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        kind TEXT NOT NULL CHECK(kind IN ('root','update','create_page','create_link')),
        target_id INTEGER,
        parent_id INTEGER,
        title TEXT NOT NULL,
        body TEXT NOT NULL,
        entities_json TEXT NOT NULL CHECK(json_valid(entities_json)),
        url TEXT,
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
        base_revision INTEGER NOT NULL CHECK(base_revision>0),
        revision INTEGER NOT NULL CHECK(revision>0),
        phase TEXT NOT NULL CHECK(phase IN ('input','preview','saved','cancelled','superseded')),
        input_field TEXT CHECK(input_field IN ('title','body','url')),
        after_message_id INTEGER NOT NULL CHECK(after_message_id>=0),
        origin_token TEXT,
        created_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL CHECK(expires_at>created_at),
        result_id INTEGER,
        saved_from_revision INTEGER,
        CHECK((kind='root' AND target_id=0 AND parent_id IS NULL)
            OR (kind='update' AND target_id>0 AND parent_id IS NOT NULL)
            OR (kind IN ('create_page','create_link')
                AND target_id IS NULL AND parent_id IS NOT NULL)),
        CHECK((phase='input' AND input_field IS NOT NULL)
            OR (phase<>'input' AND input_field IS NULL)),
        CHECK((phase='saved' AND result_id IS NOT NULL AND saved_from_revision IS NOT NULL)
            OR (phase<>'saved' AND result_id IS NULL AND saved_from_revision IS NULL))
    )""",
    """CREATE UNIQUE INDEX faq_edit_one_active ON faq_edit_drafts(actor_id)
        WHERE phase IN ('input','preview')""",
    "CREATE INDEX faq_edit_expiry ON faq_edit_drafts(expires_at)",
)
