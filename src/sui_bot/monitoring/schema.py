"""Additive bot observations; no panel changes or invented execution/refund facts."""

SCHEMA = (
    "ALTER TABLE trial_grants ADD COLUMN issued_at INTEGER",
    "CREATE INDEX trial_grant_issued_at ON trial_grants(phase,issued_at,telegram_id)",
    "CREATE INDEX payment_receipt_date ON payment_receipts(verified_at,order_id)",
    """CREATE TABLE monitoring_sources (
        kind TEXT PRIMARY KEY CHECK(kind IN (
            'start','menu','faq','connection','profile','referrals','support',
            'purchase_open','purchase_preview','purchase_payment',
            'renew_open','renew_preview','renew_payment','change_open','trial_open')),
        started_at INTEGER NOT NULL
    ) STRICT""",
    """CREATE TABLE monitoring_events (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL REFERENCES monitoring_sources(kind) ON DELETE RESTRICT,
        telegram_id INTEGER NOT NULL REFERENCES customers(telegram_id) ON DELETE RESTRICT,
        update_id INTEGER NOT NULL CHECK(update_id>=0),
        observed_at INTEGER NOT NULL,
        UNIQUE(kind,telegram_id,update_id)
    ) STRICT""",
    "CREATE INDEX monitoring_period ON monitoring_events(kind,observed_at,telegram_id)",
)
