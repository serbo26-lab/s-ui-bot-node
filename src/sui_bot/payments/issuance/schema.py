"""Freeze request bytes and forbid reopening any claimed provider-create attempt."""

SCHEMA = (
    "CREATE UNIQUE INDEX payment_reference_order_transaction "
    "ON payment_references(order_id,transaction_id)",
    """CREATE TABLE invoice_creation_intents (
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
        expires_in_seconds INTEGER CHECK(expires_in_seconds>=0 AND expires_in_seconds<=359999),
        FOREIGN KEY(order_id,transaction_id) REFERENCES payment_references(order_id,transaction_id)
            ON DELETE RESTRICT,
        CHECK((phase='prepared' AND started_at IS NULL) OR
              (phase!='prepared' AND started_at IS NOT NULL AND started_at>=prepared_at)),
        CHECK((phase='unknown' AND uncertainty IS NOT NULL) OR
              (phase!='unknown' AND uncertainty IS NULL)),
        CHECK((phase='issued' AND transaction_id IS NOT NULL AND checkout_url IS NOT NULL
               AND provider_status IS NOT NULL AND expires_in_seconds IS NOT NULL
               AND completed_at IS NOT NULL AND completed_at>=started_at) OR
              (phase!='issued' AND transaction_id IS NULL AND checkout_url IS NULL
               AND provider_status IS NULL AND expires_in_seconds IS NULL AND completed_at IS NULL))
    ) STRICT""",
    """CREATE TRIGGER invoice_intent_request_immutable BEFORE UPDATE ON invoice_creation_intents
        WHEN NEW.order_id IS NOT OLD.order_id OR NEW.request_schema IS NOT OLD.request_schema
          OR NEW.request_json IS NOT OLD.request_json
          OR NEW.request_content IS NOT OLD.request_content
          OR NEW.request_hash IS NOT OLD.request_hash OR NEW.prepared_at IS NOT OLD.prepared_at
          OR (OLD.started_at IS NOT NULL AND NEW.started_at IS NOT OLD.started_at)
        BEGIN SELECT RAISE(ABORT,'Invoice request values are immutable'); END""",
    """CREATE TRIGGER invoice_intent_phase_guard BEFORE UPDATE ON invoice_creation_intents
        WHEN NOT ((OLD.phase='prepared' AND NEW.phase='requested') OR
                  (OLD.phase='requested' AND NEW.phase IN ('unknown','issued')))
        BEGIN SELECT RAISE(ABORT,'Invoice creation cannot be reopened or rewritten'); END""",
    """CREATE TRIGGER invoice_intent_no_delete BEFORE DELETE ON invoice_creation_intents
        BEGIN SELECT RAISE(ABORT,'Invoice creation history cannot be deleted'); END""",
)
