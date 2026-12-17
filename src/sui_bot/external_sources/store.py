"""Stable source identities and capacity checks commit in one bot transaction."""

from datetime import datetime

import aiosqlite
from pydantic import ValidationError

from sui_bot.external_sources.models import (
    Catalog,
    Definition,
    Source,
    SourceConflict,
    SourceInput,
    SourceUnavailable,
    require_capacity,
)
from sui_bot.identifiers import SQLITE_INTEGER_MAX, positive
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


def source(row: aiosqlite.Row) -> Source:
    try:
        value = (
            Definition.model_validate_json(row["definition_json"]) if not row["deleted"] else None
        )
    except ValidationError:
        raise SourceUnavailable() from None
    return Source(
        row["id"],
        row["revision"],
        value,
        from_timestamp(row["checked_at"]) if row["checked_at"] is not None else None,
        bool(row["check_ok"]) if row["check_ok"] is not None else None,
        from_timestamp(row["created_at"]),
        from_timestamp(row["updated_at"]),
    )


async def snapshot(connection: aiosqlite.Connection) -> Catalog:
    async with connection.execute(
        "SELECT revision FROM external_source_settings WHERE singleton=1"
    ) as cursor:
        settings = await cursor.fetchone()
    if settings is None:
        raise SourceUnavailable()
    async with connection.execute(
        "SELECT * FROM external_sources WHERE deleted=0 ORDER BY id"
    ) as cursor:
        values = tuple(source(row) for row in await cursor.fetchall())
    return Catalog(settings["revision"], values)


async def find(connection: aiosqlite.Connection, identifier: int) -> Source:
    positive(identifier)
    async with connection.execute(
        "SELECT * FROM external_sources WHERE id=?", (identifier,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise SourceUnavailable()
    return source(row)


async def require(connection: aiosqlite.Connection, revision: int) -> Catalog:
    positive(revision)
    current = await snapshot(connection)
    if revision != current.revision or revision == SQLITE_INTEGER_MAX:
        raise SourceConflict()
    return current


async def advance(connection: aiosqlite.Connection) -> None:
    await connection.execute(
        "UPDATE external_source_settings SET revision=revision+1 WHERE singleton=1"
    )


async def add(
    connection: aiosqlite.Connection, value: SourceInput, revision: int, now: datetime
) -> int:
    current = await require(connection, revision)
    definition = Definition(
        name=value.name,
        kind=value.kind,
        delivery=value.delivery,
        source_url=value.source_url,
        links=value.links,
    )
    require_capacity(
        tuple(row.value for row in current.sources if row.value is not None) + (definition,)
    )
    timestamp = to_timestamp(now)
    async with connection.execute(
        "INSERT INTO external_sources(revision,definition_json,deleted,created_at,updated_at) "
        "VALUES(1,?,0,?,?)",
        (definition.model_dump_json(), timestamp, timestamp),
    ) as cursor:
        identifier = cursor.lastrowid
    assert identifier is not None
    await advance(connection)
    return identifier


async def edit(
    connection: aiosqlite.Connection,
    identifier: int,
    value: Definition,
    revision: int,
    now: datetime,
) -> None:
    value = Definition.model_validate(value)
    current = await require(connection, revision)
    previous = await find(connection, identifier)
    if previous.value is None:
        raise SourceUnavailable()
    if previous.revision == SQLITE_INTEGER_MAX:
        raise SourceConflict()
    require_capacity(
        tuple(
            value if row.id == identifier else row.value
            for row in current.sources
            if row.value is not None
        )
    )
    changed_input = any(
        getattr(previous.value, key) != getattr(value, key)
        for key in ("kind", "delivery", "source_url", "links")
    )
    await connection.execute(
        "UPDATE external_sources SET definition_json=?,revision=revision+1,updated_at=?,"
        "checked_at=?,check_ok=? WHERE id=?",
        (
            value.model_dump_json(),
            to_timestamp(now),
            None
            if changed_input or previous.checked_at is None
            else to_timestamp(previous.checked_at),
            None if changed_input else previous.check_ok,
            identifier,
        ),
    )
    await advance(connection)


async def remove(
    connection: aiosqlite.Connection, identifier: int, revision: int, now: datetime
) -> None:
    await require(connection, revision)
    previous = await find(connection, identifier)
    if previous.value is None:
        raise SourceUnavailable()
    if previous.revision == SQLITE_INTEGER_MAX:
        raise SourceConflict()
    await connection.execute(
        "UPDATE external_sources SET definition_json=NULL,deleted=1,revision=revision+1,"
        "updated_at=? WHERE id=?",
        (to_timestamp(now), identifier),
    )
    await advance(connection)
