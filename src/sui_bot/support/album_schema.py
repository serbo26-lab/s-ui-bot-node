"""Append-only album sources and revision-specific history presentation."""

SCHEMA = (
    "ALTER TABLE support_messages ADD COLUMN content_revision INTEGER NOT NULL DEFAULT 1 "
    "CHECK(content_revision>0)",
    "ALTER TABLE support_message_views ADD COLUMN displayed_revision INTEGER NOT NULL DEFAULT 1 "
    "CHECK(displayed_revision>0)",
    """CREATE TABLE support_media_groups (
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        chat_id INTEGER NOT NULL CHECK(chat_id=actor_id),
        group_id TEXT NOT NULL,
        ticket_id INTEGER NOT NULL,
        message_id INTEGER NOT NULL UNIQUE,
        first_source_id INTEGER NOT NULL CHECK(first_source_id>0),
        start_hash TEXT NOT NULL,
        PRIMARY KEY(actor_id,chat_id,group_id),
        FOREIGN KEY(message_id,ticket_id) REFERENCES support_messages(id,ticket_id)
    )""",
    """CREATE TABLE support_media_parts (
        actor_id INTEGER NOT NULL,
        chat_id INTEGER NOT NULL,
        group_id TEXT NOT NULL,
        source_message_id INTEGER NOT NULL CHECK(source_message_id>0),
        content_json TEXT NOT NULL CHECK(json_valid(content_json)),
        accepted_revision INTEGER NOT NULL CHECK(accepted_revision>0),
        PRIMARY KEY(actor_id,chat_id,source_message_id),
        UNIQUE(actor_id,chat_id,group_id,accepted_revision),
        FOREIGN KEY(actor_id,chat_id,group_id)
            REFERENCES support_media_groups(actor_id,chat_id,group_id)
    )""",
    """CREATE INDEX support_media_order ON support_media_parts(
        actor_id,chat_id,group_id,source_message_id)""",
    """CREATE TABLE support_history_refreshes (
        message_id INTEGER PRIMARY KEY REFERENCES support_messages(id),
        content_revision INTEGER NOT NULL CHECK(content_revision>0)
    )""",
)
