"""Reconcile a paid pause without inferring payment order from a callback."""

import aiosqlite

from sui_bot.integrations.panel.native.changes import ExistingEdit, ResumeDecision, fingerprint
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.orders.access.renewal import after_renewal, current_target
from sui_bot.orders.access.review import Review
from sui_bot.orders.access.terms import destination
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.models import NativeOrderSnapshot, Order


class PauseConflict(ApplicationUnavailable):
    def __init__(self, revision: str) -> None:
        super().__init__()
        self.revision = revision


def pause_changed(review: Review, card: NativeClient, snapshot: NativeOrderSnapshot) -> bool:
    if card.enable or not snapshot.charge.amount_minor:
        return False
    return (
        card.pause_version != review.pause_version
        or fingerprint(card) != snapshot.target.client_fingerprint
    )


async def paid_target(
    conn: aiosqlite.Connection, order_id: str, snapshot: NativeOrderSnapshot, card: NativeClient
) -> NativeOrderSnapshot:
    # Only the switch may differ. Never rebase an unrelated native edit.
    original = snapshot.target.client_fingerprint
    current = fingerprint(card)
    if original not in (current, fingerprint(card.model_copy(update={"enable": True}))):
        raise ApplicationUnavailable()
    async with conn.execute("SELECT 1 FROM payment_receipts WHERE order_id=?", (order_id,)) as cur:
        if not await cur.fetchone():
            raise ApplicationUnavailable()
    target = snapshot.target.model_copy(update={"client_fingerprint": current})
    return snapshot.model_copy(update={"target": target})


async def reviewed_edit(
    conn: aiosqlite.Connection,
    review: Review,
    order: Order,
    card: NativeClient,
    group: str,
    stamp: int,
    resume: ResumeDecision | None,
) -> ExistingEdit:
    snapshot, reset = current_target(review, card, group, stamp)
    snapshot = await after_renewal(conn, order, snapshot, card)
    changed = pause_changed(review, card, snapshot)
    if changed:
        snapshot = await paid_target(conn, order.id, snapshot, card)
    edit = destination(card, snapshot, now=stamp, full=review.full)
    if edit.reset != reset:
        raise ApplicationUnavailable()
    # Quota suspension is panel evidence, not an operator decision. A paid
    # target must still have capacity or explicitly start a new cycle.
    if not changed or card.quota_paused:
        if resume is not None:
            raise ApplicationUnavailable()
        return edit
    if resume is None and card.save_revision:
        raise PauseConflict(card.save_revision)
    if resume is None or card.save_revision != resume.revision:
        raise ApplicationUnavailable()
    return edit.model_copy(update={"resume": resume})
