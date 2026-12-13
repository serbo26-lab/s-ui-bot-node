"""Information is hidden initially; an explicit choice survives every restart."""

SCHEMA = (
    """CREATE TABLE information_settings (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
        feedback_enabled INTEGER NOT NULL DEFAULT 1 CHECK(feedback_enabled IN (0,1)),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0)
    )""",
    "INSERT INTO information_settings(singleton) VALUES(1)",
    """CREATE TABLE information_links (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        label TEXT NOT NULL CHECK(length(label)>0),
        url TEXT NOT NULL CHECK(length(url)>0),
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
        position INTEGER NOT NULL CHECK(position>=0)
    )""",
    "CREATE INDEX information_link_order ON information_links(position,id)",
)
