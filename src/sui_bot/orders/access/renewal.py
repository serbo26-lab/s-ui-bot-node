"""Recognize an intervening paid renewal without accepting an unrelated native edit."""

import aiosqlite

from sui_bot.catalog.models import PeriodTerms
from sui_bot.integrations.panel.native.changes import fingerprint
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.orders import store as orders
from sui_bot.orders.access.reversal import proof_for
from sui_bot.orders.access.review import Review
from sui_bot.orders.access.terms import DAY
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.models import NativeOrderSnapshot, Order, OrderKind
from sui_bot.payments.refunds import blocks_service
from sui_bot.storage.timestamps import to_timestamp


def advanced(review: Review, card: NativeClient, now: int) -> bool:
    prior = review.previous_next_reset
    if not prior or not card.auto_reset or not 0 < prior <= now < card.next_reset:
        return False
    original = card.model_copy(update={"next_reset": prior})
    cycle = review.cycle
    if cycle:
        # The panel sets nextReset to job time + resetDays, reopens a quota-paused
        # client and carries both byte counters into their lifetime totals.
        # A manual pause can span the boundary. New usage while off, or a
        # transition from on to off, requires reconciliation before any grant.
        reset_at = card.next_reset - card.reset_days * DAY
        if (
            (not card.enable and (cycle.enabled or card.up or card.down))
            or not prior < reset_at <= now
            or card.total_up < cycle.minimum_up
            or card.total_down < cycle.minimum_down
        ):
            return False
        original = original.model_copy(update={"enable": cycle.enabled})
    elif review.reset:
        return False
    return fingerprint(original) == review.snapshot.target.client_fingerprint


def current_target(
    review: Review, card: NativeClient, group: str, now: int
) -> tuple[NativeOrderSnapshot, bool]:
    target = review.snapshot.target.model_copy(update={"group_name": group})
    reset = review.reset
    if review.snapshot.kind == OrderKind.RENEW and advanced(review, card, now):
        target = target.model_copy(update={"client_fingerprint": fingerprint(card)})
        reset = False
    elif review.cycle and review.previous_next_reset and review.previous_next_reset <= now:
        # The deadline alone does not tell us whether usage already crossed it.
        # destination() still requires the exact original stable fingerprint.
        reset = not card.usage_cycle_open
    return review.snapshot.model_copy(update={"target": target}), reset


def continuous(applied: NativeClient, current: NativeClient) -> bool:
    return (
        fingerprint(applied) == fingerprint(current)
        and current.up >= applied.up
        and current.down >= applied.down
        and current.total_up == applied.total_up
        and current.total_down == applied.total_down
    )


def compatible(previous: PeriodTerms, current: PeriodTerms) -> bool:
    # Each independently verified charge buys its own days. Finite, one-off
    # quotas add. A cyclic quota is replaced, so its policy must agree.
    if previous.auto_reset or current.auto_reset:
        return (
            previous.reset_days == current.reset_days
            and previous.quota_bytes == current.quota_bytes
        )
    return (previous.quota_bytes is None) == (current.quota_bytes is None)


async def predecessor(
    conn: aiosqlite.Connection,
    order: Order,
    snapshot: NativeOrderSnapshot,
    observed: NativeClient,
    row: aiosqlite.Row,
    previous: NativeOrderSnapshot,
) -> NativeClient:
    """Prove a single uninterrupted paid step before walking further back."""
    if row["phase"] or not row["paid"] or not row["own"] or await blocks_service(conn, row[0]):
        raise ApplicationUnavailable()
    proof = await proof_for(conn, row[0])
    if (
        proof is None
        or proof.prior is None
        or proof.ref != order.customer_ref
        or proof.kind != OrderKind.RENEW
        or proof.reset
        or not continuous(proof.applied, observed)
    ):
        raise ApplicationUnavailable()
    if previous.offer_key != snapshot.offer_key or not compatible(previous.terms, snapshot.terms):
        raise ApplicationUnavailable()
    return proof.prior


def matches_review(previous: NativeOrderSnapshot, snapshot: NativeOrderSnapshot) -> bool:
    # Independent reviews can freeze a later state of this same client.
    # predecessor() proves each actual before/after link back to our review.
    target = snapshot.target
    return (
        previous.target.model_copy(update={"client_fingerprint": target.client_fingerprint})
        == target
    )


def already_reviewed(
    row: aiosqlite.Row, snapshot: NativeOrderSnapshot, current: NativeClient, created: int
) -> bool:
    # A new checkout may share its timestamp with an earlier completed grant.
    # A stale preflight read alone is never evidence for skipping a later grant.
    if row["observed_at"] != created or fingerprint(current) != snapshot.target.client_fingerprint:
        return False
    return continuous(NativeClient.model_validate_json(row["applied"]), current)


async def after_renewal(
    conn: aiosqlite.Connection,
    order: Order,
    snapshot: NativeOrderSnapshot,
    current: NativeClient,
) -> NativeOrderSnapshot:
    """Walk the observed effects under the writer lock used for the next claim."""
    if snapshot.kind != OrderKind.RENEW:
        return snapshot
    target = snapshot.target
    observed = current
    created = to_timestamp(order.created_at)
    async with conn.execute(
        "SELECT a.order_id,b.card,r.phase,previous.order_id AS paid,own.order_id AS own,"
        "o.customer_ref,a.observed_at,s.card AS applied "
        "FROM commercial_access_applications a JOIN service_after s ON s.order_id=a.order_id "
        "JOIN commercial_orders o ON o.id=a.order_id "
        "LEFT JOIN service_before b ON b.order_id=a.order_id "
        "LEFT JOIN service_corrections r ON r.order_id=a.order_id "
        "LEFT JOIN payment_receipts previous ON previous.order_id=a.order_id "
        "LEFT JOIN payment_receipts own ON own.order_id=? "
        "WHERE a.panel_key=? AND a.native_client_id=? AND a.observed_at>=? "
        # Only a confirmed native correction removes the effect. A refund
        # awaiting verification still needs to block the chain.
        "AND COALESCE(r.phase,'')!='corrected' ORDER BY s.sequence DESC",
        (order.id, target.panel_key, current.id, created),
    ) as cur:
        while row := await cur.fetchone():
            if already_reviewed(row, snapshot, current, created):
                break
            if not row["card"]:
                raise ApplicationUnavailable()
            previous = (await orders.get(conn, row[0], row["customer_ref"])).snapshot
            if not isinstance(previous, NativeOrderSnapshot) or not matches_review(
                previous, snapshot
            ):
                raise ApplicationUnavailable()
            observed = await predecessor(conn, order, snapshot, observed, row, previous)
            if fingerprint(observed) == target.client_fingerprint:
                updated = target.model_copy(update={"client_fingerprint": fingerprint(current)})
                return snapshot.model_copy(update={"target": updated})
    if observed is not current:
        raise ApplicationUnavailable()
    return snapshot
