"""Qualify on the second fact, without changing historical contributions."""

_QUALIFY = """
    INSERT INTO referral_contributions(order_id,invitee,observed_at,source)
    SELECT o.id,b.invitee,max(a.observed_at,r.verified_at),'native'
    FROM commercial_orders o
    JOIN commercial_access_applications a ON a.order_id=o.id AND a.phase='applied'
    JOIN payment_receipts r ON r.order_id=o.id AND r.order_amount_minor=o.amount_minor
    JOIN customers u ON u.customer_ref=o.customer_ref
    JOIN referral_bindings b ON b.invitee=u.telegram_id
    JOIN referral_policy p ON p.singleton=1 AND p.mode='enabled'
    WHERE o.id=NEW.order_id AND o.amount_minor>0 AND b.bound_at<=a.observed_at
    ON CONFLICT(order_id) DO NOTHING;
"""

SCHEMA = (
    "DROP TRIGGER referral_on_execution",
    f"""CREATE TRIGGER referral_on_execution AFTER UPDATE OF phase
        ON commercial_access_applications WHEN NEW.phase='applied'
        BEGIN {_QUALIFY} END""",
    f"""CREATE TRIGGER referral_on_receipt AFTER INSERT ON payment_receipts
        BEGIN {_QUALIFY} END""",
)
