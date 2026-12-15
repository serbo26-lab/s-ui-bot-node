"""Bot-only PLAN aliases, including one canonical alias for every existing/new offer."""

SCHEMA = (
    """CREATE TABLE catalog_plan_markers (
        marker TEXT PRIMARY KEY CHECK(length(marker)>0),
        offer_key TEXT NOT NULL REFERENCES catalog_offers(key) ON DELETE RESTRICT
    ) STRICT""",
    "INSERT INTO catalog_plan_markers(marker,offer_key) SELECT key,key FROM catalog_offers",
    """CREATE TRIGGER catalog_canonical_plan_marker AFTER INSERT ON catalog_offers
        BEGIN
            INSERT INTO catalog_plan_markers(marker,offer_key) VALUES(NEW.key,NEW.key);
        END""",
)
