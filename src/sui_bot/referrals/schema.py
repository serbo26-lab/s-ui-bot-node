"""Each application contributes at most once. Count distinct invitees, not payments."""

SCHEMA = (
    """CREATE TABLE referral_policy(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        revision INTEGER NOT NULL CHECK(revision>0),
        mode TEXT NOT NULL CHECK(mode IN ('enabled','earned','paused')),
        first_bp INTEGER NOT NULL CHECK(first_bp BETWEEN 0 AND cap_bp),
        step_bp INTEGER NOT NULL CHECK(step_bp BETWEEN 0 AND cap_bp),
        cap_bp INTEGER NOT NULL CHECK(cap_bp BETWEEN 0 AND 10000)
    ) STRICT""",
    "INSERT INTO referral_policy VALUES(1,1,'enabled',500,250,5000)",
    """CREATE TABLE referral_modes(
        revision INTEGER PRIMARY KEY, actor INTEGER NOT NULL CHECK(actor>0),
        mode TEXT NOT NULL, changed_at INTEGER NOT NULL
    ) STRICT""",
    """CREATE TABLE referral_bindings(
        invitee INTEGER PRIMARY KEY REFERENCES customers(telegram_id),
        inviter INTEGER NOT NULL REFERENCES customers(telegram_id),
        bound_at INTEGER NOT NULL, CHECK(inviter!=invitee)
    ) STRICT""",
    "CREATE INDEX referral_people ON referral_bindings(inviter,bound_at DESC,invitee)",
    """CREATE TABLE referral_contributions(
        order_id TEXT PRIMARY KEY, invitee INTEGER NOT NULL REFERENCES referral_bindings(invitee),
        observed_at INTEGER NOT NULL, source TEXT NOT NULL CHECK(source IN ('native','import'))
    ) STRICT""",
    "CREATE INDEX referral_orders ON referral_contributions(invitee,observed_at)",
    """CREATE TABLE referral_reversals(
        order_id TEXT PRIMARY KEY REFERENCES referral_contributions(order_id),
        evidence TEXT NOT NULL UNIQUE, observed_at INTEGER NOT NULL
    ) STRICT""",
    """CREATE VIEW qualified_invitees AS
        SELECT DISTINCT c.invitee FROM referral_contributions c
        WHERE NOT EXISTS (SELECT 1 FROM referral_reversals r WHERE r.order_id=c.order_id)""",
    """CREATE TRIGGER referral_on_execution AFTER UPDATE OF phase ON commercial_access_applications
        WHEN NEW.phase='applied'
        BEGIN INSERT INTO referral_contributions(order_id,invitee,observed_at,source)
        SELECT o.id,b.invitee,NEW.observed_at,'native' FROM commercial_orders o
        JOIN customers u ON u.customer_ref=o.customer_ref
        JOIN referral_bindings b ON b.invitee=u.telegram_id
        JOIN referral_policy p ON p.singleton=1 AND p.mode='enabled'
        WHERE o.id=NEW.order_id AND o.amount_minor>0 AND b.bound_at<=NEW.observed_at;
        END""",
    *(
        f"""CREATE TRIGGER {table}_no_{action} BEFORE {action} ON {table}
          BEGIN SELECT RAISE(ABORT,'Referral evidence is immutable'); END"""
        for table in (
            "referral_bindings",
            "referral_modes",
            "referral_contributions",
            "referral_reversals",
        )
        for action in ("update", "delete")
    ),
)
