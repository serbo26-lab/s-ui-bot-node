"""Active contexts and short-lived ordering cursors; existing FAQ drafts survive."""

SCHEMA = (
    """CREATE TABLE input_contexts (
        actor_id INTEGER PRIMARY KEY CHECK(actor_id>0),
        id TEXT NOT NULL UNIQUE CHECK(length(id)=32),
        feature TEXT NOT NULL CHECK(length(feature) BETWEEN 1 AND 64),
        reference TEXT NOT NULL CHECK(length(reference) BETWEEN 1 AND 128),
        awaiting INTEGER NOT NULL CHECK(awaiting IN (0,1)),
        after_update_id INTEGER NOT NULL CHECK(after_update_id>=0),
        created_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL CHECK(expires_at>created_at)
    )""",
    "CREATE INDEX input_context_expiry ON input_contexts(expires_at)",
    """CREATE TABLE input_cursors (
        actor_id INTEGER PRIMARY KEY CHECK(actor_id>0),
        update_id INTEGER NOT NULL CHECK(update_id>0),
        observed_at INTEGER NOT NULL
    )""",
    """INSERT INTO input_contexts(actor_id,id,feature,reference,awaiting,after_update_id,
        created_at,expires_at)
        SELECT actor_id,id,'faq.edit',id,phase='input',0,created_at,expires_at
        FROM faq_edit_drafts WHERE phase IN ('input','preview')""",
)
