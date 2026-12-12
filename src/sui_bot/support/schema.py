"""Legacy-compatible field meanings, with atomic invariants and durable event intent."""

SCHEMA = (
    """CREATE TABLE support_tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL CHECK(user_id>0),
        username TEXT,
        status TEXT NOT NULL CHECK(status IN ('open','answered','closed')),
        waiting_for TEXT NOT NULL CHECK(waiting_for IN ('admin','user','closed')),
        subject TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL,
        closed_at INTEGER,
        last_user_reopen_at INTEGER,
        last_admin_reply_at INTEGER,
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        CHECK((status='open' AND waiting_for='admin' AND closed_at IS NULL)
           OR (status='answered' AND waiting_for='user' AND closed_at IS NULL)
           OR (status='closed' AND waiting_for='closed'))
    )""",
    """CREATE UNIQUE INDEX support_one_active ON support_tickets(user_id)
        WHERE status IN ('open','answered')""",
    "CREATE INDEX support_tickets_user ON support_tickets(user_id,id DESC)",
    "CREATE INDEX support_waiting_deadline ON support_tickets(status,last_admin_reply_at)",
    """CREATE TABLE support_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_id INTEGER NOT NULL REFERENCES support_tickets(id),
        sender_user_id INTEGER NOT NULL CHECK(sender_user_id>=0),
        sender_role TEXT NOT NULL CHECK(sender_role IN ('user','admin','note','system')),
        message_text TEXT NOT NULL,
        entities_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(entities_json)),
        is_note INTEGER NOT NULL DEFAULT 0 CHECK(is_note IN (0,1)),
        content_type TEXT NOT NULL DEFAULT 'text',
        file_id TEXT,
        file_name TEXT,
        mime_type TEXT,
        created_at INTEGER NOT NULL,
        CHECK((sender_role='system' AND sender_user_id=0 AND is_note=0)
           OR (sender_role='note' AND sender_user_id>0 AND is_note=1)
           OR (sender_role IN ('user','admin') AND sender_user_id>0 AND is_note=0))
    )""",
    "CREATE INDEX support_messages_ticket ON support_messages(ticket_id,id)",
    "CREATE UNIQUE INDEX support_message_identity ON support_messages(id,ticket_id)",
    """CREATE TABLE support_inputs (
        actor_id INTEGER NOT NULL,
        source_key TEXT NOT NULL,
        request_hash TEXT NOT NULL,
        ticket_id INTEGER NOT NULL REFERENCES support_tickets(id),
        message_id INTEGER NOT NULL,
        PRIMARY KEY(actor_id,source_key),
        FOREIGN KEY(message_id,ticket_id) REFERENCES support_messages(id,ticket_id)
    )""",
    """CREATE TABLE support_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_id INTEGER NOT NULL REFERENCES support_tickets(id),
        kind TEXT NOT NULL,
        actor_id INTEGER NOT NULL CHECK(actor_id>=0),
        created_at INTEGER NOT NULL
    )""",
    """CREATE TABLE support_delivery_intents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_id INTEGER NOT NULL REFERENCES support_tickets(id),
        message_id INTEGER NOT NULL,
        audience TEXT NOT NULL CHECK(audience IN ('administrators','owner')),
        kind TEXT NOT NULL CHECK(kind IN ('message','auto_close')),
        created_at INTEGER NOT NULL,
        UNIQUE(message_id,audience),
        FOREIGN KEY(message_id,ticket_id) REFERENCES support_messages(id,ticket_id)
    )""",
)
