"""Original source ownership is enrolled by accepted intake, never backfilled by guessing."""

SCHEMA = (
    "CREATE UNIQUE INDEX support_form_actor ON support_forms(id,actor_id)",
    """CREATE TABLE support_original_sources (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        form_id TEXT NOT NULL,
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        source_message_id INTEGER NOT NULL CHECK(source_message_id>0),
        content_revision INTEGER NOT NULL CHECK(content_revision>0),
        topic_hash TEXT CHECK(topic_hash IS NULL OR length(topic_hash)=64),
        UNIQUE(actor_id,source_message_id),
        FOREIGN KEY(form_id,actor_id) REFERENCES support_forms(id,actor_id)
    )""",
)
