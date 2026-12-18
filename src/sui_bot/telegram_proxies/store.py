"""Catalog mutations use one transaction-local revision and stable numeric identities."""

from datetime import datetime

import aiosqlite

from sui_bot.features import store as features
from sui_bot.features.models import Feature, FeatureConflict, FeatureUnavailable
from sui_bot.identifiers import SQLITE_INTEGER_MAX, positive
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.telegram_proxies.models import (
    Catalog,
    Entry,
    ProxyConflict,
    ProxyUnavailable,
    Settings,
    Value,
)


async def snapshot(connection: aiosqlite.Connection) -> Catalog:
    async with connection.execute(
        "SELECT p.revision,p.audience,f.enabled FROM telegram_proxy_settings p "
        "JOIN feature_flags f ON f.key='proxy' WHERE p.singleton=1"
    ) as cursor:
        settings = await cursor.fetchone()
    if settings is None:
        raise ProxyUnavailable()
    async with connection.execute(
        "SELECT id,title,url,enabled,access_mode FROM telegram_proxies ORDER BY sort_order,id"
    ) as cursor:
        rows = await cursor.fetchall()
    return Catalog(
        settings["revision"],
        Settings(enabled=bool(settings["enabled"]), audience=settings["audience"]),
        tuple(
            Entry(
                row["id"],
                Value(
                    title=row["title"],
                    url=row["url"],
                    enabled=bool(row["enabled"]),
                    mode=row["access_mode"],
                ),
            )
            for row in rows
        ),
    )


async def require(connection: aiosqlite.Connection, revision: int) -> Catalog:
    positive(revision)
    current = await snapshot(connection)
    if current.revision != revision or revision == SQLITE_INTEGER_MAX:
        raise ProxyConflict()
    return current


async def advance(connection: aiosqlite.Connection) -> None:
    await connection.execute(
        "UPDATE telegram_proxy_settings SET revision=revision+1 WHERE singleton=1"
    )


def selected(catalog: Catalog, identifier: int) -> Entry:
    positive(identifier)
    item = next((row for row in catalog.entries if row.id == identifier), None)
    if item is None:
        raise ProxyUnavailable()
    return item


async def configure(connection: aiosqlite.Connection, value: Settings, revision: int) -> None:
    current = await require(connection, revision)
    changed = current.settings.enabled != value.enabled
    if changed:
        try:
            await features.configure(
                connection,
                Feature.PROXY,
                value.enabled,
                expected_revision=(await features.snapshot(connection)).revision,
            )
        except FeatureConflict:
            raise ProxyConflict() from None
        except FeatureUnavailable:
            raise ProxyUnavailable() from None
    await connection.execute(
        "UPDATE telegram_proxy_settings SET audience=?,revision=revision+? WHERE singleton=1",
        (value.audience, 0 if changed else 1),
    )


async def add(connection: aiosqlite.Connection, value: Value, revision: int, now: datetime) -> int:
    await require(connection, revision)
    async with connection.execute(
        "SELECT COALESCE(MAX(sort_order),-1) FROM telegram_proxies"
    ) as cursor:
        row = await cursor.fetchone()
    assert row is not None
    if row[0] == SQLITE_INTEGER_MAX:
        raise ProxyConflict()
    timestamp = to_timestamp(now)
    async with connection.execute(
        "INSERT INTO telegram_proxies(title,url,enabled,access_mode,sort_order,"
        "created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
        (value.title, value.url, value.enabled, value.mode, row[0] + 1, timestamp, timestamp),
    ) as cursor:
        identifier = cursor.lastrowid
    assert identifier is not None
    await advance(connection)
    return identifier


async def edit(
    connection: aiosqlite.Connection, identifier: int, value: Value, revision: int, now: datetime
) -> None:
    selected(await require(connection, revision), identifier)
    await connection.execute(
        "UPDATE telegram_proxies SET title=?,url=?,enabled=?,access_mode=?,updated_at=? WHERE id=?",
        (value.title, value.url, value.enabled, value.mode, to_timestamp(now), identifier),
    )
    await advance(connection)


async def remove(connection: aiosqlite.Connection, identifier: int, revision: int) -> None:
    selected(await require(connection, revision), identifier)
    await connection.execute("DELETE FROM telegram_proxies WHERE id=?", (identifier,))
    await advance(connection)


async def move(
    connection: aiosqlite.Connection, identifier: int, direction: int, revision: int
) -> None:
    ids = moved_identifiers(await require(connection, revision), identifier, direction)
    # Explicit reordering normalizes legacy equal sort values without changing IDs.
    await connection.executemany(
        "UPDATE telegram_proxies SET sort_order=? WHERE id=?", enumerate(ids)
    )
    await advance(connection)


def moved_identifiers(catalog: Catalog, identifier: int, direction: int) -> list[int]:
    if type(direction) is not int or direction not in {-1, 1}:
        raise ValueError("An entry moves one position up or down")
    selected(catalog, identifier)
    ids = [row.id for row in catalog.entries]
    origin = ids.index(identifier)
    target = origin + direction
    if not 0 <= target < len(ids):
        raise ProxyUnavailable()
    ids[origin], ids[target] = ids[target], ids[origin]
    return ids
