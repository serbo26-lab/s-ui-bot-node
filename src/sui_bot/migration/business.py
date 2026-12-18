"""Normalize business records with no external I/O and no synthetic payment receipts."""

import json
from datetime import datetime
from uuid import NAMESPACE_OID, uuid5

import aiosqlite

from sui_bot.catalog import draft_store
from sui_bot.catalog.markers.repository import add
from sui_bot.catalog.models import OfferMetadata, SaleState
from sui_bot.features.models import Feature
from sui_bot.migration.exchange import HistoricalOrder, Package, Plan
from sui_bot.reminders.models import Kind, QueueItem, Target
from sui_bot.reminders.settings import configure, snapshot
from sui_bot.storage.timestamps import to_timestamp


def stamp(value: datetime | None) -> int | None:
    return to_timestamp(value) if value is not None else None


async def people(conn: aiosqlite.Connection, data: Package) -> None:
    for person in data.customers:
        item = person.identity
        if person.last_seen > data.exported_at or (
            person.first_seen and person.first_seen > person.last_seen
        ):
            raise ValueError("Inconsistent activity dates")
        reference = (
            "cu_" + uuid5(NAMESPACE_OID, data.source_archive + ":" + str(item.telegram_id)).hex
        )
        await conn.execute(
            "INSERT INTO customers(customer_ref,telegram_id,username,first_name,last_name,"
            "language_code,first_seen_at,last_seen_at,message_reachable_at,message_unreachable_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                reference,
                item.telegram_id,
                item.username,
                item.first_name,
                item.last_name,
                item.language_code,
                stamp(person.first_seen),
                stamp(person.last_seen),
                stamp(person.reachable_at),
                stamp(person.unreachable_at),
            ),
        )
    for restriction in sorted(data.restrictions, key=lambda r: r.at):
        await conn.execute(
            "INSERT INTO customer_restrictions(command_id,telegram_id,actor_id,blocked,reason,"
            "created_at) VALUES(?,?,?,?,?,?)",
            (
                restriction.id,
                restriction.customer,
                restriction.actor,
                int(restriction.blocked),
                restriction.reason,
                stamp(restriction.at),
            ),
        )
    for flag, enabled in data.switches.items():
        if flag == Feature.INFORMATION:
            if enabled != data.information.enabled:
                raise ValueError("Inconsistent Information settings")
        else:
            await conn.execute(
                "UPDATE feature_flags SET enabled=? WHERE key=?", (int(enabled), flag.value)
            )


def validate_plan(plan: Plan) -> None:
    if plan.state != SaleState.DRAFT and (
        not any(p.enabled for p in plan.periods) or not plan.group
    ):
        raise ValueError("Incomplete commercial plan")
    if (plan.group is None) != (plan.verified_at is None):
        raise ValueError("Incomplete native group evidence")


async def catalog(conn: aiosqlite.Connection, data: Package) -> None:
    for plan in data.plans:
        validate_plan(plan)
        await draft_store.create(
            conn,
            plan.key,
            OfferMetadata(title=plan.title, description=plan.description),
            now=data.exported_at,
        )
        for marker in plan.markers(data.server_code):
            await add(conn, marker, plan.key)
        for revision, period in enumerate(plan.periods, 1):
            await draft_store.add_period(
                conn,
                plan.key,
                period.key,
                period.terms,
                expected_revision=revision,
                now=data.exported_at,
                enabled=period.enabled,
            )
        if plan.group:
            if plan.state == SaleState.PUBLISHED and not plan.group.ready:
                raise ValueError("Unready published group")
            await conn.execute(
                "INSERT INTO catalog_native_group_bindings VALUES(?,?,?,?,?)",
                (
                    plan.key,
                    data.panel_key,
                    plan.group.name,
                    plan.group.fingerprint(),
                    stamp(plan.verified_at),
                ),
            )
        await conn.execute("UPDATE catalog_offers SET state=? WHERE key=?", (plan.state, plan.key))


def unresolved(order: HistoricalOrder, plans: set[str]) -> bool:
    return (
        order.unresolved
        or (
            order.applied_at is None
            and (order.verified_at or order.manual_at)
            and (not order.charge or not order.terms or order.offer not in plans)
            and order.refunded_minor != (order.received_minor or order.verified_minor)
        )
        or bool(
            (order.verified_at or order.manual_at)
            and not order.applied_at
            and (
                not order.refunded_minor
                or (order.received_minor or order.verified_minor) != order.refunded_minor
            )
        )
        or (
            order.provider == "platega"
            and not order.verified_at
            and not order.manual_at
            and order.status != "CANCELED"
            and not (
                order.applied_at and order.charge is not None and order.charge.amount_minor == 0
            )
        )
    )


def check_dates(order: HistoricalOrder, exported_at: datetime) -> None:
    moments = (
        order.created,
        order.manual_at,
        order.verified_at,
        order.refunded_at,
        order.applied_at,
        order.qualification_at,
    )
    if any(moment and moment > exported_at for moment in moments) or any(
        event.at > exported_at for event in order.events
    ):
        raise ValueError("Order evidence postdates the export")


async def finances(conn: aiosqlite.Connection, data: Package) -> None:
    cfg = data.referral_policy
    await conn.execute(
        "UPDATE referral_policy SET mode=?,first_bp=?,step_bp=?,cap_bp=?",
        (cfg.mode, cfg.first_bp, cfg.step_bp, cfg.cap_bp),
    )
    bound = {binding.invitee: binding.at for binding in data.bindings}
    for b in data.bindings:
        await conn.execute(
            "INSERT INTO referral_bindings VALUES(?,?,?)", (b.invitee, b.inviter, stamp(b.at))
        )
    plans = {plan.key for plan in data.plans}
    for order in data.orders:
        if order.provider == "test_stars":
            continue
        check_dates(order, data.exported_at)
        unknown = unresolved(order, plans)
        await conn.execute(
            "INSERT INTO historical_orders VALUES(?,?,?,?,?,?,?)",
            (
                order.id,
                order.owner,
                stamp(order.created),
                order.provider,
                order.transaction,
                order.model_dump_json(),
                int(unknown),
            ),
        )
        if order.qualification_at:
            if order.owner not in bound or bound[order.owner] > order.qualification_at:
                raise ValueError("Unmatched qualification")
            key = "import:" + order.id
            await conn.execute(
                "INSERT INTO referral_contributions VALUES(?,?,?,'import')",
                (key, order.owner, stamp(order.qualification_at)),
            )
            if order.refunded_at and order.refunded_minor == (
                order.received_minor or order.verified_minor
            ):
                await conn.execute(
                    "INSERT INTO referral_reversals VALUES(?,?,?)",
                    (key, key, stamp(order.refunded_at)),
                )


async def reminders(conn: aiosqlite.Connection, data: Package) -> None:
    await configure(conn, await snapshot(conn), data.reminder_policy)
    people = {u.identity.telegram_id for u in data.customers}
    for mark in data.reminder_marks:
        if mark.owner not in people:
            raise ValueError("Unknown reminder recipient")
        target = Target(data.panel_key, mark.client, mark.owner, Kind.PAID, "", "", mark.expiry)
        await conn.execute(
            "INSERT INTO historical_reminder_marks VALUES(?,?,?,?)",
            (
                QueueItem(target, mark.stage).reference,
                stamp(mark.at),
                mark.result,
                mark.model_dump_json(),
            ),
        )
    await conn.executemany(
        "INSERT INTO historical_reminder_events VALUES(?,?,?,?,?)",
        [
            (event.kind, event.id, stamp(event.at), event.digest, json.dumps(event.payload))
            for event in data.reminder_archive
        ],
    )
