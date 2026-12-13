"""One latest keyboard intent per existing customer; no independent user registry."""

SCHEMA = (
    """CREATE TABLE menu_keyboard_receipts (
        telegram_id INTEGER PRIMARY KEY REFERENCES customers(telegram_id),
        fingerprint TEXT NOT NULL CHECK(length(fingerprint)=64),
        job_id TEXT NOT NULL UNIQUE REFERENCES telegram_delivery_jobs(id),
        last_update_id INTEGER CHECK(last_update_id>0)
    )""",
)
