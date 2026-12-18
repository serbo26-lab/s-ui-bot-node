"""One immutable transport outcome per native service command in bot SQL."""

SCHEMA = (
    """CREATE TABLE native_edit_receipts(
       application TEXT UNIQUE REFERENCES commercial_access_applications(order_id),
       correction TEXT UNIQUE REFERENCES service_corrections(order_id),
       maintenance INTEGER UNIQUE REFERENCES access_maintenance(id),
       outcome TEXT NOT NULL CHECK(outcome IN ('acknowledged','unknown','rejected')),
       recorded_at INTEGER NOT NULL,
       CHECK((application IS NOT NULL)+(correction IS NOT NULL)+(maintenance IS NOT NULL)=1)
    ) STRICT""",
    *(
        f"""CREATE TRIGGER native_edit_no_{action} BEFORE {action} ON native_edit_receipts
        BEGIN SELECT RAISE(ABORT,'Preserve native command outcome'); END"""
        for action in ("update", "delete")
    ),
    """CREATE TRIGGER require_application_outcome BEFORE UPDATE ON commercial_access_applications
       WHEN NEW.phase='applied' AND (OLD.conversion_json IS NOT NULL
         OR json_extract(OLD.target_json,'$.client_id') IS NOT NULL
         OR EXISTS (SELECT 1 FROM native_edit_receipts
                    WHERE application=OLD.order_id AND outcome='rejected'))
       AND NOT EXISTS (SELECT 1 FROM native_edit_receipts
         WHERE application=OLD.order_id AND outcome!='rejected')
       BEGIN SELECT RAISE(ABORT,'Missing native application outcome'); END""",
    """CREATE TRIGGER require_correction_outcome BEFORE UPDATE ON service_corrections
       WHEN NEW.phase='corrected' AND NOT EXISTS (SELECT 1 FROM native_edit_receipts
         WHERE correction=OLD.order_id AND outcome='acknowledged')
       BEGIN SELECT RAISE(ABORT,'Missing native correction outcome'); END""",
    """CREATE TRIGGER require_maintenance_outcome BEFORE UPDATE ON access_maintenance
       WHEN NEW.phase='done' AND NOT EXISTS (SELECT 1 FROM native_edit_receipts
         WHERE maintenance=OLD.id AND outcome!='rejected')
       BEGIN SELECT RAISE(ABORT,'Missing native maintenance outcome'); END""",
    # Full verified reimbursement and a definitive rejection can arrive in either order.
    "DROP TRIGGER require_unsent_refund",
    """CREATE TRIGGER require_unsent_refund BEFORE INSERT ON refunded_before_service
       WHEN EXISTS (
         SELECT 1 FROM commercial_access_applications a WHERE a.order_id=NEW.order_id
         AND (a.phase='applied' OR NOT EXISTS (
           SELECT 1 FROM native_edit_receipts e
           WHERE e.application=a.order_id AND e.outcome='rejected')))
       OR NOT EXISTS (
         SELECT 1 FROM payment_adjustments p JOIN payment_receipts r ON r.order_id=p.order_id
         WHERE p.id=NEW.adjustment_id AND p.order_id=NEW.order_id AND p.state='full'
           AND p.cumulative=r.received_amount_minor)
       BEGIN SELECT RAISE(ABORT,'Full refund before native service required'); END""",
    """CREATE TRIGGER settle_rejected_edit AFTER INSERT ON native_edit_receipts
       WHEN NEW.application IS NOT NULL AND NEW.outcome='rejected'
       BEGIN
         INSERT INTO refunded_before_service
         SELECT NEW.application,p.id FROM payment_adjustments p
         WHERE p.order_id=NEW.application AND p.state='full' ORDER BY p.id LIMIT 1;
       END""",
    """CREATE TRIGGER settle_refunded_rejection AFTER INSERT ON payment_adjustments
       WHEN NEW.state='full' AND EXISTS (
         SELECT 1 FROM native_edit_receipts
         WHERE application=NEW.order_id AND outcome='rejected')
       BEGIN INSERT INTO refunded_before_service VALUES(NEW.order_id,NEW.id); END""",
    # Existing uncompleted edits have no trustworthy record of the send result.
    """UPDATE commercial_access_applications SET phase='needs_review'
       WHERE phase='claimed' AND (conversion_json IS NOT NULL
         OR json_extract(target_json,'$.client_id') IS NOT NULL)""",
    "UPDATE service_corrections SET phase='review' WHERE phase='claimed'",
    "UPDATE access_maintenance SET phase='review' WHERE phase='claimed'",
)
