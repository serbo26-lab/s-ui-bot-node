"""One recoverable history publication with an optional ordinary-media footer."""

SCHEMA = (
    """CREATE TABLE support_presentations (
        view_token TEXT PRIMARY KEY,
        footer_token TEXT NOT NULL UNIQUE,
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        ticket_id INTEGER NOT NULL REFERENCES support_tickets(id),
        original_message_id INTEGER NOT NULL CHECK(original_message_id>0),
        requires_admin INTEGER NOT NULL CHECK(requires_admin IN (0,1)),
        phase TEXT NOT NULL CHECK(phase IN
            ('primary','fallback','controls','complete','failed','ambiguous','abandoned')),
        primary_job TEXT REFERENCES telegram_delivery_jobs(id),
        fallback_job TEXT NOT NULL REFERENCES telegram_delivery_jobs(id),
        controls_job TEXT REFERENCES telegram_delivery_jobs(id),
        cleanup_job TEXT REFERENCES telegram_delivery_jobs(id),
        markup_json TEXT NOT NULL CHECK(json_valid(markup_json)),
        displayed_json TEXT NOT NULL CHECK(json_valid(displayed_json)),
        shown_message_id INTEGER CHECK(shown_message_id>0),
        replaces_token TEXT,
        completed_at INTEGER,
        CHECK((phase='complete' AND shown_message_id IS NOT NULL AND completed_at IS NOT NULL)
           OR (phase<>'complete' AND completed_at IS NULL))
    )""",
    "CREATE INDEX support_presentation_work ON support_presentations(phase,actor_id)",
    """CREATE TABLE support_ui_artifacts (
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        message_id INTEGER NOT NULL CHECK(message_id>0),
        view_token TEXT NOT NULL REFERENCES support_presentations(view_token),
        cleanup_job TEXT UNIQUE REFERENCES telegram_delivery_jobs(id),
        PRIMARY KEY(actor_id,message_id)
    )""",
    "CREATE INDEX support_ui_owner ON support_ui_artifacts(view_token)",
)
