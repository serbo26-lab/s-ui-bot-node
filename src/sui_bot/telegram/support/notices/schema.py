"""Resolve each public intent once and retain each recipient's delivery outcome."""

SCHEMA = (
    "ALTER TABLE support_presentations ADD COLUMN mark_seen INTEGER NOT NULL DEFAULT 1 "
    "CHECK(mark_seen IN (0,1))",
    "ALTER TABLE support_presentations ADD COLUMN refresh_source_token TEXT",
    "CREATE UNIQUE INDEX support_one_history_refresh "
    "ON support_presentations(refresh_source_token) WHERE refresh_source_token IS NOT NULL",
    "CREATE TABLE support_inline_refreshes ("
    "form_id TEXT PRIMARY KEY REFERENCES support_forms(id),"
    "context_token TEXT NOT NULL,revision INTEGER NOT NULL CHECK(revision>0),"
    "job_id TEXT NOT NULL UNIQUE REFERENCES telegram_delivery_jobs(id))",
    "CREATE TABLE support_refresh_checks (source_token TEXT PRIMARY KEY "
    "REFERENCES navigation_views(token) ON DELETE CASCADE,"
    "revision INTEGER NOT NULL CHECK(revision>0))",
    "CREATE TABLE support_notice_resolutions ("
    "intent_id INTEGER PRIMARY KEY REFERENCES support_delivery_intents(id),"
    "resolved_at INTEGER NOT NULL)",
    """CREATE TABLE support_notices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        intent_id INTEGER NOT NULL REFERENCES support_notice_resolutions(intent_id),
        ticket_id INTEGER NOT NULL REFERENCES support_tickets(id),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        requires_admin INTEGER NOT NULL CHECK(requires_admin IN (0,1)),
        view_token TEXT NOT NULL UNIQUE,
        markup_json TEXT NOT NULL CHECK(json_valid(markup_json)),
        phase TEXT NOT NULL DEFAULT 'queued' CHECK(phase IN
            ('queued','controls','current','superseded','opened','failed','ambiguous','stopped')),
        send_job TEXT NOT NULL UNIQUE REFERENCES telegram_delivery_jobs(id),
        controls_job TEXT UNIQUE REFERENCES telegram_delivery_jobs(id),
        cleanup_job TEXT UNIQUE REFERENCES telegram_delivery_jobs(id),
        publication_token TEXT UNIQUE REFERENCES support_presentations(view_token),
        directory_token TEXT,
        message_id INTEGER CHECK(message_id>0),
        created_at INTEGER NOT NULL,
        completed_at INTEGER,
        UNIQUE(intent_id,actor_id),
        CHECK(phase NOT IN ('controls','current','superseded','opened') OR message_id IS NOT NULL),
        CHECK(phase<>'current' OR completed_at IS NOT NULL)
    )""",
    "CREATE UNIQUE INDEX support_one_current_notice ON support_notices(ticket_id,actor_id) "
    "WHERE phase='current'",
    "CREATE INDEX support_notice_work ON support_notices(phase,id)",
)
