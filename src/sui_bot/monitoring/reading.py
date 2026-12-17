"""One bot snapshot reads the existing registry and verified receipts, without panel calls."""

import aiosqlite

from sui_bot.monitoring.models import Count, Event, Money, MonitoringUnavailable, Users, Window
from sui_bot.storage.timestamps import from_timestamp, to_timestamp
from sui_bot.users.availability import UNREACHABLE

EXCLUDE = "telegram_id NOT IN (SELECT value FROM json_each(?))"


async def users(connection: aiosqlite.Connection, window: Window, administrators: str) -> Users:
    since = to_timestamp(window.since) if window.since else None
    until = to_timestamp(window.until)
    async with connection.execute(
        "SELECT COUNT(*) AS total,COALESCE(SUM(" + UNREACHABLE + "),0) AS unreachable,"
        "SUM(first_seen_at IS NULL) AS unknown,"
        "SUM(first_seen_at>=? AND first_seen_at<=?) AS new,"
        "SUM(last_seen_at>=? AND last_seen_at<=?) AS active "
        "FROM customers WHERE " + EXCLUDE,
        (since, until, since, until, administrators),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise MonitoringUnavailable()
    return Users(
        row["total"],
        row["unreachable"],
        (row["new"] or 0) if since is not None else None,
        (row["active"] or 0) if since is not None else None,
        row["unknown"] or 0,
    )


async def events(
    connection: aiosqlite.Connection, window: Window, administrators: str
) -> tuple[tuple[Event, Count], ...]:
    async with connection.execute("SELECT kind,started_at FROM monitoring_sources") as cursor:
        sources = {Event(row[0]): from_timestamp(row[1]) for row in await cursor.fetchall()}
    since, until = to_timestamp(window.since) if window.since else None, to_timestamp(window.until)
    async with connection.execute(
        "SELECT kind,COUNT(*) FROM monitoring_events WHERE "
        + EXCLUDE
        + " AND (? IS NULL OR observed_at>=?) AND observed_at<=? GROUP BY kind",
        (administrators, since, since, until),
    ) as cursor:
        counts = {Event(row[0]): row[1] for row in await cursor.fetchall()}
    available = {kind: at for kind, at in sources.items() if at <= window.until}
    return tuple(
        (
            kind,
            Count(
                counts.get(kind, 0) if kind in available else None,
                sources.get(kind),
                kind not in available or window.since is None or sources[kind] > window.since,
            ),
        )
        for kind in Event
    )


async def money(connection: aiosqlite.Connection, window: Window, administrators: str) -> Money:
    since, until = to_timestamp(window.since) if window.since else None, to_timestamp(window.until)
    payments, total = 0, 0
    async with connection.execute(
        "SELECT r.order_amount_minor,o.amount_minor,o.currency,o.scale "
        "FROM payment_receipts r JOIN commercial_orders o ON o.id=r.order_id "
        "JOIN customers c ON c.customer_ref=o.customer_ref WHERE c."
        + EXCLUDE
        + " AND (? IS NULL OR r.verified_at>=?) AND r.verified_at<=?",
        (administrators, since, since, until),
    ) as cursor:
        while rows := await cursor.fetchmany(128):
            for row in rows:
                if row[0] != row[1] or row[2:] != ("RUB", 2):
                    raise MonitoringUnavailable()
                payments += 1
                total += row[0]
    # Python integers preserve exact totals even beyond SQLite SUM's integer range.
    return Money(payments, total)


async def issued_trials(
    connection: aiosqlite.Connection, window: Window, administrators: str
) -> Count:
    since, until = to_timestamp(window.since) if window.since else None, to_timestamp(window.until)
    async with connection.execute(
        "SELECT SUM(phase='issued' AND issued_at IS NULL) AS undated,"
        "MIN(CASE WHEN phase='issued' THEN issued_at END) AS first,"
        "SUM(phase='issued' AND (? IS NULL OR issued_at>=?) AND issued_at<=?) AS dated,"
        "SUM(phase IN ('started','recovery')) AS uncertain "
        "FROM trial_grants WHERE " + EXCLUDE + " AND created_at<=?",
        (since, since, until, administrators, until),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise MonitoringUnavailable()
    undated = bool(row["undated"])
    partial = undated or bool(row["uncertain"])
    first = from_timestamp(row["first"]) if row["first"] is not None else None
    if since is None:
        # Undated genuinely issued grants count in All, but future observations do not.
        return Count((row["dated"] or 0) + (row["undated"] or 0), first, partial)
    return Count(None if undated else row["dated"] or 0, first, partial)
