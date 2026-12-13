"""Candidate catalog schema; sale state separates safe drafts from live offers."""

SCHEMA = (
    """CREATE TABLE catalog_offers (
        key TEXT PRIMARY KEY CHECK(length(key) BETWEEN 1 AND 48),
        title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 256),
        description TEXT NOT NULL,
        entities_json TEXT NOT NULL CHECK(json_valid(entities_json)),
        state TEXT NOT NULL DEFAULT 'draft' CHECK(state IN ('draft','hidden','published')),
        position INTEGER NOT NULL CHECK(position>=0),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL CHECK(updated_at>=created_at)
    ) STRICT""",
    "CREATE INDEX catalog_order ON catalog_offers(state,position,key)",
    """CREATE TABLE catalog_periods (
        offer_key TEXT NOT NULL REFERENCES catalog_offers(key) ON DELETE RESTRICT,
        key TEXT NOT NULL CHECK(length(key) BETWEEN 1 AND 48),
        days INTEGER NOT NULL CHECK(days>0),
        price_minor INTEGER NOT NULL CHECK(price_minor>0),
        currency TEXT NOT NULL DEFAULT 'RUB' CHECK(currency='RUB'),
        scale INTEGER NOT NULL DEFAULT 2 CHECK(scale=2),
        quota_bytes INTEGER CHECK(quota_bytes IS NULL OR quota_bytes>0),
        auto_reset INTEGER NOT NULL CHECK(auto_reset IN (0,1)),
        reset_days INTEGER CHECK(reset_days IS NULL OR reset_days>0),
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
        position INTEGER NOT NULL CHECK(position>=0),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        PRIMARY KEY(offer_key,key),
        CHECK(quota_bytes IS NOT NULL OR (auto_reset=0 AND reset_days IS NULL)),
        CHECK((auto_reset=1 AND reset_days IS NOT NULL) OR
              (auto_reset=0 AND reset_days IS NULL))
    ) STRICT""",
    "CREATE INDEX catalog_period_order ON catalog_periods(offer_key,position,key)",
)
