"""Forward-only nullable advisory expiry; retain migration 28 and every recorded attempt."""

from sui_bot.payments.issuance.schema import SCHEMA as ORIGINAL_SCHEMA

# Versioned DDL is deliberately retained rather than changing the previously merged schema.
SCHEMA = (
    "DROP TRIGGER invoice_intent_request_immutable",
    "DROP TRIGGER invoice_intent_phase_guard",
    "DROP TRIGGER invoice_intent_no_delete",
    """CREATE TABLE invoice_creation_intents_expiry (
        order_id TEXT PRIMARY KEY REFERENCES commercial_orders(id) ON DELETE RESTRICT,
        request_schema INTEGER NOT NULL CHECK(request_schema=1),
        request_json TEXT NOT NULL CHECK(json_valid(request_json)),
        request_content BLOB NOT NULL
            CHECK(length(request_content)>0 AND length(request_content)<=16384),
        request_hash TEXT NOT NULL CHECK(length(request_hash)=64),
        phase TEXT NOT NULL CHECK(phase IN ('prepared','requested','unknown','issued')),
        prepared_at INTEGER NOT NULL,
        started_at INTEGER,
        completed_at INTEGER,
        uncertainty TEXT CHECK(uncertainty IN ('provider_error','local_commit_error')),
        transaction_id TEXT,
        checkout_url TEXT,
        provider_status TEXT,
        expires_in_seconds INTEGER CHECK(expires_in_seconds>=0),
        FOREIGN KEY(order_id,transaction_id) REFERENCES payment_references(order_id,transaction_id)
            ON DELETE RESTRICT,
        CHECK((phase='prepared' AND started_at IS NULL) OR
              (phase!='prepared' AND started_at IS NOT NULL AND started_at>=prepared_at)),
        CHECK((phase='unknown' AND uncertainty IS NOT NULL) OR
              (phase!='unknown' AND uncertainty IS NULL)),
        CHECK((phase='issued' AND transaction_id IS NOT NULL AND checkout_url IS NOT NULL
               AND provider_status IS NOT NULL
               AND completed_at IS NOT NULL AND completed_at>=started_at) OR
              (phase!='issued' AND transaction_id IS NULL AND checkout_url IS NULL
               AND provider_status IS NULL AND expires_in_seconds IS NULL AND completed_at IS NULL))
    ) STRICT""",
    "INSERT INTO invoice_creation_intents_expiry "
    "(order_id,request_schema,request_json,request_content,request_hash,phase,prepared_at,"
    "started_at,completed_at,uncertainty,transaction_id,checkout_url,provider_status,"
    "expires_in_seconds) "
    "SELECT order_id,request_schema,request_json,request_content,request_hash,phase,prepared_at,"
    "started_at,completed_at,uncertainty,transaction_id,checkout_url,provider_status,"
    "expires_in_seconds "
    "FROM invoice_creation_intents",
    "DROP TABLE invoice_creation_intents",
    "ALTER TABLE invoice_creation_intents_expiry RENAME TO invoice_creation_intents",
) + ORIGINAL_SCHEMA[-3:]
