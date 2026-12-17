"""Persist the final absolute entitlement before sending a single native edit."""

import logging
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime

from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.group_facts import verified_group
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.changes import ExistingEdit
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.orders import store as orders
from sui_bot.orders.access.review import Panel, Review, bound, owner
from sui_bot.orders.access.terms import destination
from sui_bot.orders.application import store
from sui_bot.orders.application.models import Application, ApplicationPhase, ApplicationUnavailable
from sui_bot.orders.models import Order
from sui_bot.storage.database import Database

LOGGER = logging.getLogger(__name__)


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
                LOGGER.warning("Existing access requires fresh native evidence")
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
        if not isinstance(saved.target, ExistingEdit) or saved.panel_key != self.key:
            raise ApplicationUnavailable()
        if saved.phase == ApplicationPhase.APPLIED:
            return saved
        card = await self.panel.client(saved.target.client_id)
        async with self.db.transaction() as conn:
            return await store.result(
                conn, order, card if saved.target.applied(card) else None, at=self.clock()
            )

    async def send(self, order: Order, actor: int, review: Review) -> Application:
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
            if (
                await owner(conn, actor, card) != review.source_key
                or await bound(conn, review.choice.offer, self.key) != group.name
            ):
                raise ApplicationUnavailable()
            now = self.clock()
            target = review.snapshot.target.model_copy(update={"group_name": group.name})
            snapshot = review.snapshot.model_copy(update={"target": target})
            edit = destination(card, snapshot, now=int(now.timestamp()), full=review.full)
            if edit.reset != review.reset:
                raise ApplicationUnavailable()
            saved = await store.claim(conn, order, actor, self.key, edit, conversion=None, at=now)
            await conn.execute(
                "INSERT INTO service_before VALUES(?,?)",
                (order.id, NativeClient.model_validate(card).model_dump_json(by_alias=True)),
            )
        with suppress(PanelError):
            await self.panel.edit_access(edit)
        return saved
