"""Price a specific owned native client and reserve only after the same review still holds."""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Protocol
from uuid import uuid4

import aiosqlite

from sui_bot import warp_access
from sui_bot.catalog import entries
from sui_bot.catalog.binding import store as bindings
from sui_bot.catalog.binding.models import GroupReader
from sui_bot.catalog.group_facts import verified_group
from sui_bot.catalog.models import CatalogKey, Offer, Period, Positive, SaleState, Value
from sui_bot.features import store as policies
from sui_bot.integrations.panel.native.changes import ExistingEdit, fingerprint
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.orders import admission, store
from sui_bot.orders.access.terms import destination, remaining, renewable
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.models import Charge, NativeOrderSnapshot, Order, OrderKind, RequestKey
from sui_bot.orders.pricing import prorated_change
from sui_bot.orders.targets import NativeTarget
from sui_bot.referrals.service import summary
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.subscriptions.markers import paid_markers
from sui_bot.users.store import reference_for_actor


class Panel(GroupReader, Protocol):
    async def client(self, client_id: int) -> NativeClient: ...
    async def edit_access(self, target: ExistingEdit) -> None: ...


class Choice(Value):
    client_id: Positive
    kind: OrderKind
    offer: CatalogKey
    period: CatalogKey | None = None


class Cycle(Value):
    enabled: bool
    minimum_up: int
    minimum_down: int


class Review(Value):
    choice: Choice
    source_key: CatalogKey
    source_revision: Positive
    source_title: str
    source_period: Period | None
    snapshot: NativeOrderSnapshot
    full: bool
    reset: bool
    previous_quota: int
    previous_expiry: int
    window_revision: int
    resulting_quota: int | None = None
    previous_next_reset: int | None = None
    pause_version: str | None = None
    cycle: Cycle | None = None

    def matches(self, fresh: Review) -> bool:
        if not self.cycle or not fresh.cycle:
            return self == fresh
        # Traffic may have increased since the review. Do not ignore a reset
        # or a change to the original enable flag or to the purchased terms.
        return (
            fresh.cycle.minimum_up >= self.cycle.minimum_up
            and fresh.cycle.minimum_down >= self.cycle.minimum_down
            and fresh.cycle.enabled == self.cycle.enabled
            and fresh.model_copy(update={"cycle": self.cycle}) == self
        )


async def window(conn: aiosqlite.Connection) -> tuple[int, int]:
    async with conn.execute("SELECT revision,days FROM renewal_policy WHERE singleton=1") as cur:
        row = await cur.fetchone()
    if row is None:
        raise ApplicationUnavailable()
    return row[0], row[1]


async def owner(conn: aiosqlite.Connection, actor: int, client: NativeClient) -> str:
    async with conn.execute("SELECT marker,offer_key FROM catalog_plan_markers") as cur:
        markers = paid_markers(client.desc, {r[0]: r[1] for r in await cur.fetchall()})
    if markers is None or markers.telegram_id != actor:
        raise ApplicationUnavailable()
    return markers.offer_key


async def require_idle(conn: aiosqlite.Connection, panel_key: str, client_id: int) -> None:
    async with conn.execute(
        "SELECT 1 FROM access_maintenance WHERE panel_key=? AND client_id=? "
        "AND (phase IN ('claimed','review') OR (phase='pending' AND transfer_id IS NOT NULL)) "
        "UNION ALL SELECT 1 FROM trial_pruning WHERE panel_key=? AND client_id=? LIMIT 1",
        (panel_key, client_id, panel_key, client_id),
    ) as cur:
        if await cur.fetchone():
            raise ApplicationUnavailable()


async def bound(conn: aiosqlite.Connection, offer: str, panel_key: str) -> str:
    mapping = await bindings.binding(conn, offer)
    if mapping is None or mapping.panel_key != panel_key:
        raise ApplicationUnavailable()
    return mapping.group_name


def selected_period(target: Offer, choice: Choice) -> Period:
    for period in target.periods:
        if period.available and period.key == choice.period:
            return period
    raise ApplicationUnavailable()


def price_remaining_time(
    source: Offer, target: Offer, choice: Choice, duration: timedelta
) -> tuple[Period | None, Period, Charge, bool]:
    calc = prorated_change(source.periods, target.periods, duration)
    if calc.charge is None or choice.period is not None:
        raise ApplicationUnavailable()
    return calc.source_period, calc.target_period, calc.charge, False


def price(
    source: Offer, target: Offer, card: NativeClient, choice: Choice, now: int, days: int
) -> tuple[Period | None, Period, Charge, bool]:
    if source.state == SaleState.DRAFT:
        raise ApplicationUnavailable()
    if choice.kind == OrderKind.RENEW:
        if source.key != target.key or not renewable(card.expiry, now, days):
            raise ApplicationUnavailable()
    elif choice.kind == OrderKind.CHANGE:
        if target.key == source.key or target.state != SaleState.PUBLISHED:
            raise ApplicationUnavailable()
        duration = remaining(card.expiry, now)
        if duration:
            return price_remaining_time(source, target, choice, duration)
    else:
        raise ApplicationUnavailable()
    selected = selected_period(target, choice)
    return (
        None,
        selected,
        Charge(base_minor=selected.terms.price_minor),
        choice.kind == OrderKind.CHANGE,
    )


async def quote(
    conn: aiosqlite.Connection,
    actor: int,
    card: NativeClient,
    choice: Choice,
    panel_key: str,
    group: NativeGroupFacts,
    now: int,
) -> Review:
    await require_idle(conn, panel_key, card.id)
    if choice.client_id != card.id or not group.ready:
        raise ApplicationUnavailable()
    if not (await policies.snapshot(conn)).enabled(store.ACTION[choice.kind]):
        raise ApplicationUnavailable()
    source = await entries.load(conn, await owner(conn, actor, card))
    target = await entries.load(conn, choice.offer)
    if await bound(conn, choice.offer, panel_key) != group.name:
        raise ApplicationUnavailable()
    rev, days = await window(conn)
    old, period, base, full = price(source, target, card, choice, now, days)
    charge = (await summary(conn, actor)).charge(base.base_minor) if base.base_minor else base
    snapshot = NativeOrderSnapshot(
        kind=choice.kind,
        offer_key=target.key,
        offer_revision=target.revision,
        period_key=period.key,
        period_revision=period.revision,
        terms=period.terms,
        metadata=target.metadata,
        charge=charge,
        target=NativeTarget(
            panel_key=panel_key,
            group_name=group.name,
            group_fingerprint=group.fingerprint(),
            client_id=card.id,
            client_name=card.name,
            client_fingerprint=fingerprint(card),
        ),
    )
    edit = destination(card, snapshot, now=now, full=full)
    minimum_up, minimum_down = card.total_up, card.total_down
    if not card.usage_cycle_open:
        minimum_up += card.up
        minimum_down += card.down
    return Review(
        choice=choice,
        source_key=source.key,
        source_revision=source.revision,
        source_title=source.metadata.title,
        source_period=old,
        snapshot=snapshot,
        full=full,
        reset=edit.reset,
        previous_quota=card.volume,
        previous_expiry=card.expiry,
        window_revision=rev,
        resulting_quota=edit.volume,
        previous_next_reset=card.next_reset,
        pause_version=card.pause_version,
        cycle=Cycle(
            enabled=card.enable,
            minimum_up=minimum_up,
            minimum_down=minimum_down,
        )
        if choice.kind == OrderKind.RENEW and card.auto_reset and period.terms.auto_reset
        else None,
    )


class AccessReviews:
    def __init__(
        self, db: Database, panel: Panel, panel_key: str, allowed: Callable[[int], bool]
    ) -> None:
        self.db, self.panel, self.key, self.allowed = db, panel, panel_key, allowed

    async def facts(self, choice: Choice) -> tuple[NativeClient, NativeGroupFacts]:
        async with self.db.connect() as conn:
            group = await bound(conn, choice.offer, self.key)
        if choice.kind == OrderKind.CHANGE:
            await warp_access.validate(self.db, self.panel, self.key, "plan:" + choice.offer)
        return await self.panel.client(choice.client_id), await verified_group(
            self.panel, self.key, group, self.db, "plan:" + choice.offer
        )

    def require(self, view: View) -> None:
        if view.requires_admin or view.actor_id != view.chat_id or not self.allowed(view.actor_id):
            raise NavigationUnavailable()

    async def prepare(self, origin: View, choice: Choice, now: datetime) -> tuple[str, Review]:
        self.require(origin)
        card, group = await self.facts(choice)
        request = uuid4().hex
        async with self.db.transaction() as conn:
            await require_current(conn, origin, now=now)
            ref = await reference_for_actor(conn, origin.actor_id)
            if ref is None:
                raise ApplicationUnavailable()
            await admission.require_clear(conn, ref)
            value = await quote(
                conn, origin.actor_id, card, choice, self.key, group, int(now.timestamp())
            )
            await conn.execute(
                "INSERT INTO access_reviews VALUES(?,?,?,?,?)",
                (
                    request,
                    origin.actor_id,
                    origin.token,
                    value.model_dump_json(),
                    to_timestamp(origin.expires_at),
                ),
            )
        return request, value

    async def confirm(self, view: View, request: RequestKey, now: datetime) -> Order:
        self.require(view)
        actor = view.actor_id
        async with (
            self.db.connect() as conn,
            conn.execute(
                "SELECT proposal FROM access_reviews WHERE actor=? AND request_key=? "
                "AND origin_token=? AND expires_at>?",
                (actor, request, view.parent_token, to_timestamp(now)),
            ) as cur,
        ):
            row = await cur.fetchone()
        if row is None:
            raise NavigationUnavailable()
        saved = Review.model_validate_json(row[0])
        card, group = await self.facts(saved.choice)
        async with self.db.transaction() as conn:
            self.require(view)
            await require_current(conn, view, now=now)
            ref = await reference_for_actor(conn, actor)
            if ref is None:
                raise ApplicationUnavailable()
            previous = await store.replay(conn, ref, request, saved.snapshot)
            if previous:
                return previous
            current = await quote(
                conn, actor, card, saved.choice, self.key, group, int(now.timestamp())
            )
            if not saved.matches(current):
                raise ApplicationUnavailable()
            order = await store.reserve(conn, ref, request, current.snapshot, now=now)
            await conn.execute(
                "INSERT INTO access_decisions VALUES(?,?,?)", (order.id, request, to_timestamp(now))
            )
            return order
