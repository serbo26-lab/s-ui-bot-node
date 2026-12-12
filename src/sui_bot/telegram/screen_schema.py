"""A positive compact-screen receipt releases ownership held across uncertain edits."""

SCHEMA = (
    """CREATE TABLE screen_presentations (
        view_token TEXT PRIMARY KEY REFERENCES navigation_views(token) ON DELETE CASCADE,
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        message_id INTEGER NOT NULL CHECK(message_id>0),
        phase TEXT NOT NULL CHECK(phase IN ('pending','complete')),
        created_at INTEGER NOT NULL,
        completed_at INTEGER,
        CHECK((phase='pending' AND completed_at IS NULL)
           OR (phase='complete' AND completed_at IS NOT NULL))
    )""",
    "CREATE TABLE screen_replacement_sources ("
    "view_token TEXT NOT NULL REFERENCES screen_presentations(view_token) ON DELETE CASCADE,"
    "source_token TEXT NOT NULL,PRIMARY KEY(view_token,source_token))",
    "CREATE INDEX screen_source_lookup ON screen_replacement_sources(source_token,view_token)",
    "INSERT INTO screen_presentations(view_token,actor_id,message_id,phase,created_at) "
    "SELECT p.view_token,p.actor_id,p.original_message_id,'pending',v.created_at "
    "FROM support_presentations p JOIN navigation_views v ON v.token=p.view_token "
    "WHERE p.phase<>'complete' AND EXISTS(SELECT 1 FROM navigation_messages n "
    "WHERE n.active_token IN (p.view_token,p.footer_token))",
    "INSERT INTO screen_replacement_sources(view_token,source_token) "
    "SELECT p.view_token,p.replaces_token FROM support_presentations p "
    "JOIN screen_presentations receipt ON receipt.view_token=p.view_token "
    "WHERE p.replaces_token IS NOT NULL",
)
