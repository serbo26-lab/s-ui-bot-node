"""Persist the final absolute entitlement before sending a single native edit."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

import aiosqlite

from sui_bot import local_access, remarks, warp_access
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.group_facts import verified_group
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.changes import ExistingEdit, ResumeDecision
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.orders import store as orders
from sui_bot.orders.access.disposition import record_expiry
from sui_bot.orders.access.pause import reviewed_edit
from sui_bot.orders.access.review import Panel, Review, bound, owner
from sui_bot.orders.application import edits, store
from sui_bot.orders.application.models import Application, ApplicationPhase, ApplicationUnavailable
from sui_bot.orders.models import Order, OrderKind
from sui_bot.payments.refunds import blocks_service
from sui_bot.storage.database import Database

LOGGER = logging.getLogger(__name__)
PLAN_PREFIX = "plan:"


async def change_listeners(
    conn: aiosqlite.Connection,
    panel: str,
    source: str,
    ids: list[int] | None,
    card: NativeClient,
    edit: ExistingEdit,
) -> ExistingEdit:
    if ids is None:
        previous = await local_access.read(conn, panel, PLAN_PREFIX + source)
        if not previous.revision:
            return edit
        ids = []
    return edit.model_copy(update={"local_ids": ids, "previous_ids": card.inbounds})


def expired_change(review: Review, now: datetime) -> bool:
    return (
        review.snapshot.kind == OrderKind.CHANGE
        and not review.full
        and review.previous_expiry <= int(now.timestamp())
    )


def utc() -> datetime:
    return datetime.now(UTC)


class AccessWorker(PeriodicWorker):
    def __init__(
        self,
        db: Database,
        panel: Panel,
        key: str,
        clock: Callable[[], datetime] = utc,
        *,
        administrator: Callable[[int], bool] | None = None,
    ) -> None:
        self.db, self.panel, self.key, self.clock = db, panel, key, clock
        self.administrator = administrator
        self.after = ""
        super().__init__(self.scan, name="existing-access", interval=30, logger=LOGGER)

    async def scan(self) -> None:
        async with (
            self.db.connect() as conn,
            conn.execute(
                "SELECT d.order_id FROM access_decisions d "
                "JOIN commercial_orders o ON o.id=d.order_id "
                "JOIN service_authorizations s ON s.order_id=d.order_id "
                "LEFT JOIN commercial_access_applications a ON a.order_id=d.order_id "
                f"WHERE d.order_id>? AND {store.PENDING_APPLICATION} "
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

    async def apply(self, key: str, *, resume: ResumeDecision | None = None) -> Application:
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
            if saved is None and await blocks_service(conn, key):
                raise ApplicationUnavailable()
        if order.snapshot != review.snapshot or review.snapshot.target.panel_key != self.key:
            raise ApplicationUnavailable()
        if saved is None:
            saved = await self.send(order, row[0], review, resume)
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

    async def send(
        self, order: Order, actor: int, review: Review, resume: ResumeDecision | None = None
    ) -> Application | None:
        now = self.clock()
        if expired_change(review, now):
            async with self.db.transaction() as conn:
                await record_expiry(conn, order.id, now)
                return await store.read(conn, order.id)
        async with self.db.connect() as conn:
            current = await bound(conn, review.choice.offer, self.key)
        group = await verified_group(
            self.panel, self.key, current, self.db, PLAN_PREFIX + review.choice.offer
        )
        if not group.ready:
            raise ApplicationUnavailable()
        card = await self.panel.client(review.choice.client_id)
        scope = PLAN_PREFIX + review.choice.offer
        selection = (
            await warp_access.validate(self.db, self.panel, self.key, scope)
            if review.snapshot.kind == OrderKind.CHANGE
            else None
        )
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
            if resume and not (self.administrator and self.administrator(resume.administrator)):
                raise ApplicationUnavailable()
            edit = await reviewed_edit(
                conn, review, order, card, group.name, int(now.timestamp()), resume
            )
            if selection is not None:
                label = await remarks.desired(
                    conn, PLAN_PREFIX + review.choice.offer, card.name, self.key, card
                )
                edit = edit.model_copy(
                    update={
                        "remark": label,
                        "warp": await warp_access.desired(conn, self.key, scope, selection, card),
                        "previous_remark": card.remark if label is not None else None,
                    }
                )
                edit = await change_listeners(
                    conn, self.key, review.source_key, group.local_ids, card, edit
                )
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
