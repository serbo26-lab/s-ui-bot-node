"""Displayed-message receipts do not infer that unseen history was read."""

SCHEMA = (
    """CREATE TABLE support_message_views (
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        ticket_id INTEGER NOT NULL,
        message_id INTEGER NOT NULL,
        displayed_at INTEGER NOT NULL,
        PRIMARY KEY(actor_id,message_id),
        FOREIGN KEY(message_id,ticket_id) REFERENCES support_messages(id,ticket_id)
    )""",
    """CREATE INDEX support_directory ON support_tickets(
        CASE status WHEN 'open' THEN 0 WHEN 'answered' THEN 1 ELSE 2 END,
        updated_at DESC,id DESC)""",
    """CREATE INDEX support_owner_directory ON support_tickets(user_id,
        CASE status WHEN 'open' THEN 0 WHEN 'answered' THEN 1 ELSE 2 END,
        updated_at DESC,id DESC)""",
)
