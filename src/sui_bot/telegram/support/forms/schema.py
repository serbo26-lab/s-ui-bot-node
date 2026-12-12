"""Retain the publication selected for a saved form across process restarts."""

SCHEMA = (
    "ALTER TABLE support_presentation_intents ADD COLUMN publication_token TEXT "
    "REFERENCES support_presentations(view_token)",
    "ALTER TABLE support_presentation_intents ADD COLUMN completed_at INTEGER",
    "ALTER TABLE support_presentation_intents ADD COLUMN stopped_code TEXT "
    "CHECK(stopped_code IN ('access_revoked','origin_unavailable','ticket_unavailable'))",
    "CREATE INDEX support_sender_pending "
    "ON support_presentation_intents(completed_at,stopped_code)",
    "CREATE TABLE support_form_ui (form_id TEXT PRIMARY KEY REFERENCES support_forms(id),"
    "prompt_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE)",
)
