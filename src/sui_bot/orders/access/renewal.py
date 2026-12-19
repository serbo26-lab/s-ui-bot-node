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
        # The scheduled cycle is due, but S-UI has not advanced it yet.
        # destination() still requires the exact original stable fingerprint.
        reset = True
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


async def after_renewal(
    conn: aiosqlite.Connection,
    order: Order,
    snapshot: NativeOrderSnapshot,
    current: NativeClient,
) -> NativeOrderSnapshot:
    """Compare the last observed effect under the same writer lock as the next claim."""
    if snapshot.kind != OrderKind.RENEW:
        return snapshot
    target = snapshot.target
    async with conn.execute(
        "SELECT a.order_id,b.card,r.phase,previous.order_id,own.order_id "
        "FROM commercial_access_applications a JOIN service_after s ON s.order_id=a.order_id "
        "LEFT JOIN service_before b ON b.order_id=a.order_id "
        "LEFT JOIN service_corrections r ON r.order_id=a.order_id "
        "LEFT JOIN payment_receipts previous ON previous.order_id=a.order_id "
        "LEFT JOIN payment_receipts own ON own.order_id=? "
        "WHERE a.panel_key=? AND a.native_client_id=? AND a.observed_at>=? "
        "ORDER BY s.sequence DESC LIMIT 1",
        (order.id, target.panel_key, current.id, to_timestamp(order.created_at)),
    ) as cur:
        row = await cur.fetchone()
    if not row or not row[1] or row[2] == "corrected":
        return snapshot
    before = NativeClient.model_validate_json(row[1])
    if fingerprint(before) != target.client_fingerprint:
        return snapshot
    # A worker may have read the original card before its peer committed.
    # Do not consume a claim on that stale read, even if it matches the invoice.
    if row[2] or not row[3] or not row[4] or await blocks_service(conn, row[0]):
        raise ApplicationUnavailable()
    proof = await proof_for(conn, row[0])
    if (
        proof is None
        or proof.ref != order.customer_ref
        or proof.kind != OrderKind.RENEW
        or proof.reset
        or not continuous(proof.applied, current)
    ):
        raise ApplicationUnavailable()
    previous = (await orders.get(conn, proof.order, proof.ref)).snapshot
    if (
        not isinstance(previous, NativeOrderSnapshot)
        or previous.offer_key != snapshot.offer_key
        or previous.target != target
        or not compatible(previous.terms, snapshot.terms)
    ):
        raise ApplicationUnavailable()
    updated = target.model_copy(update={"client_fingerprint": fingerprint(current)})
    return snapshot.model_copy(update={"target": updated})
