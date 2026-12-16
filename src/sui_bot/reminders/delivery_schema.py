"""Bot-owned frozen notice generations and bounded run facts, never native rights."""

SCHEMA = (
    """CREATE TABLE reminder_generations (
        id INTEGER PRIMARY KEY,
        reference TEXT NOT NULL CHECK(length(reference)=64),
        generation INTEGER NOT NULL CHECK(generation>0),
        item_json TEXT NOT NULL CHECK(json_valid(item_json)),
        policy_json TEXT NOT NULL CHECK(json_valid(policy_json)),
        template_key TEXT NOT NULL,
        template_revision INTEGER NOT NULL CHECK(template_revision>0),
        view_token TEXT NOT NULL UNIQUE REFERENCES navigation_views(token),
        markup_json TEXT NOT NULL CHECK(json_valid(markup_json)),
        send_job TEXT NOT NULL UNIQUE REFERENCES telegram_delivery_jobs(id),
        controls_job TEXT UNIQUE REFERENCES telegram_delivery_jobs(id),
        controls_retired_at INTEGER,
        prepared_at INTEGER NOT NULL,
        invalidated_at INTEGER,
        invalidation_code TEXT,
        CHECK((invalidated_at IS NULL AND invalidation_code IS NULL)
           OR (invalidated_at IS NOT NULL AND invalidation_code IS NOT NULL)),
        UNIQUE(reference,generation)
    ) STRICT""",
    "CREATE INDEX reminder_generation_latest ON reminder_generations(reference,generation DESC)",
    """CREATE TABLE reminder_runs (
        id INTEGER PRIMARY KEY,
        source TEXT NOT NULL CHECK(source IN ('manual','automatic')),
        reference TEXT NOT NULL,
        actor_id INTEGER CHECK(actor_id>0),
        phase TEXT NOT NULL CHECK(phase IN
          ('requested','running','complete','failed','interrupted')),
        requested_at INTEGER NOT NULL,
        started_at INTEGER,
        finished_at INTEGER,
        lease TEXT,
        lease_until INTEGER,
        observed_at INTEGER,
        candidates INTEGER CHECK(candidates>=0),
        rejected INTEGER NOT NULL DEFAULT 0 CHECK(rejected>=0),
        error_code TEXT,
        CHECK((source='manual' AND actor_id IS NOT NULL)
           OR (source='automatic' AND actor_id IS NULL)),
        CHECK((phase='running' AND lease IS NOT NULL AND lease_until IS NOT NULL)
           OR (phase<>'running' AND lease IS NULL AND lease_until IS NULL)),
        UNIQUE(source,reference)
    ) STRICT""",
    "CREATE UNIQUE INDEX reminder_single_run ON reminder_runs(phase) WHERE phase='running'",
    """CREATE TABLE reminder_run_items (
        run_id INTEGER NOT NULL REFERENCES reminder_runs(id),
        generation_id INTEGER NOT NULL REFERENCES reminder_generations(id),
        PRIMARY KEY(run_id,generation_id)
    ) STRICT""",
)
