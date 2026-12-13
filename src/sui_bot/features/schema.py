"""Information reuses its existing switch; all other agreed controls start enabled."""

SCHEMA = (
    """CREATE TABLE feature_settings (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0)
    ) STRICT""",
    "INSERT INTO feature_settings(singleton) VALUES(1)",
    """CREATE TABLE feature_flags (
        key TEXT PRIMARY KEY CHECK(key IN (
            'trial','catalog','subscriptions','profile','support','faq','proxy','renew','change')),
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1))
    ) STRICT""",
    "INSERT INTO feature_flags(key,enabled) VALUES "
    "('trial',1),('catalog',1),('subscriptions',1),('profile',1),"
    "('support',1),('faq',1),('proxy',1),('renew',1),('change',1)",
)
