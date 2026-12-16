"""Bot-owned URL catalog; no proxy server lifecycle or native database changes."""

SCHEMA = (
    """CREATE TABLE telegram_proxy_settings (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        revision INTEGER NOT NULL CHECK(revision>0),
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
        audience TEXT NOT NULL CHECK(audience IN ('paid_only','paid_or_trial'))
    ) STRICT""",
    "INSERT INTO telegram_proxy_settings VALUES(1,1,0,'paid_only')",
    """CREATE TABLE telegram_proxies (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        url TEXT NOT NULL,
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
        access_mode TEXT NOT NULL
            CHECK(access_mode IN ('inherit','public','paid_only','paid_or_trial')),
        sort_order INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    ) STRICT""",
    "CREATE INDEX telegram_proxy_order ON telegram_proxies(sort_order,id)",
)
