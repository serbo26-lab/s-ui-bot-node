"""Append-only purchased values and one global customer creation/application hold."""

SCHEMA = (
    """CREATE TABLE commercial_orders (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        customer_ref TEXT NOT NULL REFERENCES customers(customer_ref) ON DELETE RESTRICT,
        request_key TEXT NOT NULL CHECK(length(request_key)=32),
        kind TEXT NOT NULL CHECK(kind IN ('purchase','renew','change')),
        offer_key TEXT NOT NULL,
        period_key TEXT NOT NULL,
        snapshot_json TEXT NOT NULL CHECK(json_valid(snapshot_json)),
        snapshot_hash TEXT NOT NULL CHECK(length(snapshot_hash)=64),
        amount_minor INTEGER NOT NULL CHECK(amount_minor>=0),
        currency TEXT NOT NULL CHECK(currency='RUB'),
        scale INTEGER NOT NULL CHECK(scale=2),
        created_at INTEGER NOT NULL,
        UNIQUE(customer_ref,request_key),
        UNIQUE(customer_ref,id),
        FOREIGN KEY(offer_key,period_key) REFERENCES catalog_periods(offer_key,key)
            ON DELETE RESTRICT
    ) STRICT""",
    "CREATE INDEX commercial_orders_customer ON commercial_orders(customer_ref,created_at,id)",
    """CREATE TABLE commercial_order_holds (
        customer_ref TEXT PRIMARY KEY,
        order_id TEXT NOT NULL UNIQUE,
        FOREIGN KEY(customer_ref,order_id) REFERENCES commercial_orders(customer_ref,id)
            ON DELETE RESTRICT
    ) STRICT""",
    """CREATE TRIGGER commercial_orders_no_update BEFORE UPDATE ON commercial_orders
        BEGIN SELECT RAISE(ABORT,'Purchased order values are immutable'); END""",
    """CREATE TRIGGER commercial_orders_no_delete BEFORE DELETE ON commercial_orders
        BEGIN SELECT RAISE(ABORT,'Commercial order history cannot be deleted'); END""",
)
