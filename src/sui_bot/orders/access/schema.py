"""An explicit free decision is neither a manual authorization nor a payment."""

SCHEMA = (
    """CREATE TABLE renewal_policy(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), revision INTEGER NOT NULL,
        days INTEGER NOT NULL CHECK(days>=0)
    ) STRICT""",
    "INSERT INTO renewal_policy VALUES(1,1,30)",
    """CREATE TABLE access_reviews(
        request_key TEXT PRIMARY KEY, actor INTEGER NOT NULL REFERENCES customers(telegram_id),
        origin_token TEXT NOT NULL, proposal TEXT NOT NULL CHECK(json_valid(proposal)),
        expires_at INTEGER NOT NULL
    ) STRICT""",
    """CREATE TABLE access_decisions(
        order_id TEXT PRIMARY KEY REFERENCES commercial_orders(id),
        request_key TEXT NOT NULL UNIQUE REFERENCES access_reviews(request_key),
        confirmed_at INTEGER NOT NULL
    ) STRICT""",
    *(
        f"""CREATE TRIGGER {table}_no_{action} BEFORE {action} ON {table}
          BEGIN SELECT RAISE(ABORT,'Existing access evidence is immutable'); END"""
        for table in ("access_reviews", "access_decisions")
        for action in ("update", "delete")
    ),
    """CREATE TRIGGER access_decision_order BEFORE INSERT ON access_decisions
       WHEN NOT EXISTS (SELECT 1 FROM commercial_orders o JOIN customers c
          ON c.customer_ref=o.customer_ref JOIN access_reviews r ON r.request_key=o.request_key
          WHERE o.id=NEW.order_id AND o.kind IN ('renew','change') AND c.telegram_id=r.actor
          AND r.request_key=NEW.request_key AND r.expires_at>NEW.confirmed_at
          AND o.created_at=NEW.confirmed_at)
       BEGIN SELECT RAISE(ABORT,'No matching access decision'); END""",
    "DROP VIEW service_authorizations",
    """CREATE VIEW service_authorizations AS
        SELECT order_id,min(stamp) AS created_at FROM (
         SELECT order_id,created_at AS stamp FROM paid_order_obligations UNION ALL
         SELECT order_id,authorized_at FROM manual_fulfillments UNION ALL
         SELECT d.order_id,d.confirmed_at FROM access_decisions d
          JOIN commercial_orders o ON o.id=d.order_id WHERE o.amount_minor=0 AND o.kind='change'
        ) GROUP BY order_id""",
)
