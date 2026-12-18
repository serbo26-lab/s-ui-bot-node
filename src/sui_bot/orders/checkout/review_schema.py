"""Durable commercial preview retained with the original navigation context."""

SCHEMA = (
    """CREATE TABLE purchase_reviews (
        request_key TEXT PRIMARY KEY CHECK(length(request_key)=32),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        proposal_json TEXT NOT NULL CHECK(json_valid(proposal_json))
    ) STRICT""",
    "CREATE INDEX purchase_reviews_origin ON purchase_reviews(origin_token)",
)
