"""Financial evidence and entitlement correction are independent durable facts."""

SCHEMA = (
    """CREATE TABLE service_before (
 order_id TEXT PRIMARY KEY REFERENCES commercial_access_applications(order_id),
 card TEXT NOT NULL CHECK(json_valid(card))
) STRICT""",
    """CREATE TABLE service_after (
 sequence INTEGER PRIMARY KEY,
 order_id TEXT NOT NULL UNIQUE REFERENCES commercial_access_applications(order_id),
 card TEXT NOT NULL CHECK(json_valid(card))
) STRICT""",
    """CREATE TABLE service_corrections (
 order_id TEXT PRIMARY KEY REFERENCES commercial_access_applications(order_id),
 phase TEXT NOT NULL CHECK(phase IN ('claimed','corrected','review')),
 proposal TEXT CHECK(proposal IS NULL OR json_valid(proposal)),
 observed_at INTEGER NOT NULL,
 CHECK(proposal IS NOT NULL OR phase='review')
) STRICT""",
    """CREATE TRIGGER require_refund BEFORE INSERT ON service_corrections
 WHEN NEW.phase='corrected' OR NOT EXISTS (
   SELECT 1 FROM payment_adjustments p JOIN payment_receipts r ON r.order_id=p.order_id
   JOIN commercial_access_applications a ON a.order_id=p.order_id AND a.phase='applied'
   WHERE p.order_id=NEW.order_id AND p.state='full')
 BEGIN SELECT RAISE(ABORT,'Full original payment and execution required'); END""",
    """CREATE TRIGGER correction_transition BEFORE UPDATE ON service_corrections
 WHEN OLD.phase!='claimed' OR NEW.phase='claimed' OR NEW.proposal IS NOT OLD.proposal
 OR NEW.order_id!=OLD.order_id OR NEW.observed_at<OLD.observed_at
 BEGIN SELECT RAISE(ABORT,'Invalid correction transition'); END""",
    """CREATE TRIGGER correction_guard BEFORE DELETE ON service_corrections
 BEGIN SELECT RAISE(ABORT,'Preserve correction evidence'); END""",
    *(
        f"""CREATE TRIGGER {table}_{action} BEFORE {action} ON {table}
 BEGIN SELECT RAISE(ABORT,'Preserve native service evidence'); END"""
        for table in ("service_before", "service_after")
        for action in ("update", "delete")
    ),
)
