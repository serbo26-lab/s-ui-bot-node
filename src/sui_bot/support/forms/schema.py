"""A prompt does not reserve a ticket; final posting gates remain atomic."""

SCHEMA = (
    """CREATE TABLE support_forms (
        id TEXT PRIMARY KEY,
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        kind TEXT NOT NULL CHECK(kind IN ('create','reply','note')),
        phase TEXT NOT NULL CHECK(phase IN ('topic','message','saved','cancelled')),
        requires_admin INTEGER NOT NULL CHECK(requires_admin IN (0,1)),
        ticket_id INTEGER REFERENCES support_tickets(id),
        subject TEXT,
        username TEXT,
        origin_token TEXT NOT NULL,
        after_message_id INTEGER NOT NULL CHECK(after_message_id>=0),
        result_message_id INTEGER,
        submitted_message_id INTEGER CHECK(submitted_message_id>0),
        created_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL CHECK(expires_at>created_at),
        CHECK((phase='saved' AND ticket_id IS NOT NULL AND result_message_id IS NOT NULL
               AND submitted_message_id IS NOT NULL)
           OR (phase<>'saved' AND result_message_id IS NULL AND submitted_message_id IS NULL)),
        CHECK(kind='create' OR ticket_id IS NOT NULL),
        CHECK(phase<>'topic' OR kind='create'),
        CHECK(kind<>'note' OR requires_admin=1),
        CHECK(kind<>'create' OR requires_admin=0),
        FOREIGN KEY(result_message_id,ticket_id) REFERENCES support_messages(id,ticket_id)
    )""",
    """CREATE UNIQUE INDEX support_one_form ON support_forms(actor_id)
        WHERE phase IN ('topic','message')""",
    """CREATE TABLE support_presentation_intents (
        form_id TEXT PRIMARY KEY REFERENCES support_forms(id),
        created_at INTEGER NOT NULL
    )""",
)
