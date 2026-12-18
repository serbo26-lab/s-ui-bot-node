"""Persist the final absolute entitlement before sending a single native edit."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.group_facts import verified_group
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.changes import ExistingEdit, fingerprint
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.orders import store as orders
from sui_bot.orders.access.disposition import record_expiry
from sui_bot.orders.access.review import Panel, Review, bound, owner
from sui_bot.orders.access.terms import destination
from sui_bot.orders.application import edits, store
from sui_bot.orders.application.models import Application, ApplicationPhase, ApplicationUnavailable
from sui_bot.orders.models import NativeOrderSnapshot, Order, OrderKind
from sui_bot.storage.database import Database

LOGGER = logging.getLogger(__name__)


def expired_change(review: Review, now: datetime) -> bool:
    return (
        review.snapshot.kind == OrderKind.CHANGE
        and not review.full
        and review.previous_expiry <= int(now.timestamp())
    )


def current_target(review: Review, card: NativeClient, group: str, now: int) -> NativeOrderSnapshot:
    target = review.snapshot.target.model_copy(update={"group_name": group})
    before = review.previous_next_reset
    if (
        review.snapshot.kind == OrderKind.RENEW
        and not review.reset
        and card.auto_reset
        and before is not None
        and 0 < before <= now < card.next_reset
        and fingerprint(card.model_copy(update={"next_reset": before})) == target.client_fingerprint
    ):
        # A normal panel reset may advance the cycle after the user confirmed.
        # The purchased renewal still preserves usage in the current cycle.
        target = target.model_copy(update={"client_fingerprint": fingerprint(card)})
    return review.snapshot.model_copy(update={"target": target})


def utc() -> datetime:
    return datetime.now(UTC)


class AccessWorker(PeriodicWorker):
    def __init__(
        self, db: Database, panel: Panel, key: str, clock: Callable[[], datetime] = utc
    ) -> None:
        self.db, self.panel, self.key, self.clock = db, panel, key, clock
        self.after = ""
        super().__init__(self.scan, name="existing-access", interval=30, logger=LOGGER)

    async def scan(self) -> None:
        async with (
            self.db.connect() as conn,
            conn.execute(
                "SELECT d.order_id FROM access_decisions d "
                "JOIN service_authorizations s ON s.order_id=d.order_id "
                "LEFT JOIN commercial_access_applications a ON a.order_id=d.order_id "
                "WHERE d.order_id>? AND (a.phase='claimed' OR a.phase IS NULL) "
                "AND NOT EXISTS (SELECT 1 FROM expired_access_changes e "
                "WHERE e.order_id=d.order_id) "
                "ORDER BY d.order_id LIMIT 8",
                (self.after,),
            ) as cur,
        ):
            rows = tuple(await cur.fetchall())
        for row in rows:
            self.after = row[0]
            try:
                await self.apply(row[0])
            except PanelError, GroupUnavailable, ApplicationUnavailable, ValueError:
                LOGGER.warning(
                    "Existing access requires fresh native evidence",
                    extra={"service_code": "access_evidence"},
                )
        if len(rows) < 8:
            self.after = ""

    async def apply(self, key: str) -> Application:
        async with (
            self.db.connect() as conn,
            conn.execute(
                "SELECT r.actor,r.proposal,o.customer_ref FROM access_decisions d "
                "JOIN service_authorizations s ON s.order_id=d.order_id "
                "JOIN access_reviews r ON r.request_key=d.request_key "
                "JOIN commercial_orders o ON o.id=d.order_id WHERE o.id=?",
                (key,),
            ) as cur,
        ):
            row = await cur.fetchone()
            if row is None:
                raise ApplicationUnavailable()
            review = Review.model_validate_json(row[1])
            order = await orders.get(conn, key, row[2])
            saved = await store.read(conn, key)
        if order.snapshot != review.snapshot or review.snapshot.target.panel_key != self.key:
            raise ApplicationUnavailable()
        if saved is None:
            saved = await self.send(order, row[0], review)
        if saved is None:
            raise ApplicationUnavailable()
        if not isinstance(saved.target, ExistingEdit) or saved.panel_key != self.key:
            raise ApplicationUnavailable()
        if saved.phase == ApplicationPhase.APPLIED or not saved.can_readback:
            return saved
        card = await self.panel.client(saved.target.client_id)
        async with self.db.transaction() as conn:
            return await store.result(
                conn, order, card if saved.target.applied(card) else None, at=self.clock()
            )

    async def send(self, order: Order, actor: int, review: Review) -> Application | None:
        now = self.clock()
        if expired_change(review, now):
            async with self.db.transaction() as conn:
                await record_expiry(conn, order.id, now)
                return await store.read(conn, order.id)
        async with self.db.connect() as conn:
            current = await bound(conn, review.choice.offer, self.key)
        group = await verified_group(self.panel, self.key, current)
        if not group.ready:
            raise ApplicationUnavailable()
        card = await self.panel.client(review.choice.client_id)
        async with self.db.transaction() as conn:
            existing = await store.read(conn, order.id)
            if existing is not None:
                return existing
            now = self.clock()
            if expired_change(review, now):
                await record_expiry(conn, order.id, now)
                return None
            if (
                await owner(conn, actor, card) != review.source_key
                or await bound(conn, review.choice.offer, self.key) != group.name
            ):
                raise ApplicationUnavailable()
            stamp = int(now.timestamp())
            snapshot = current_target(review, card, group.name, stamp)
            edit = destination(card, snapshot, now=stamp, full=review.full)
            if edit.reset != review.reset:
                raise ApplicationUnavailable()
            await store.claim(conn, order, actor, self.key, edit, conversion=None, at=now)
            await conn.execute(
                "INSERT INTO service_before VALUES(?,?)",
                (order.id, NativeClient.model_validate(card).model_dump_json(by_alias=True)),
            )
        await edits.send(
            self.db, edits.Operation.APPLICATION, order.id, self.panel.edit_access(edit)
        )
        async with self.db.connect() as conn:
            return await store.require(conn, order.id)
