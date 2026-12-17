"""Publish a complete check against its source revision, preserving last-good data."""

from datetime import datetime

import aiosqlite

from sui_bot.external_sources import store
from sui_bot.external_sources.models import (
    Definition,
    Link,
    SourceCapacity,
    SourceConflict,
    SourceUnavailable,
    require_capacity,
)
from sui_bot.identifiers import SQLITE_INTEGER_MAX, positive
from sui_bot.storage.timestamps import to_timestamp


async def checked(
    connection: aiosqlite.Connection,
    identifier: int,
    links: tuple[Link, ...] | None,
    revision: int,
    now: datetime,
) -> bool:
    positive(revision)
    current = await store.snapshot(connection)
    source = await store.find(connection, identifier)
    if source.value is None:
        raise SourceUnavailable()
    if revision != source.revision or revision == SQLITE_INTEGER_MAX:
        raise SourceConflict()
    candidate = source.value
    if links is not None:
        candidate = Definition.model_validate({**candidate.model_dump(), "links": links})
        try:
            require_capacity(
                tuple(
                    candidate if row.id == identifier else row.value
                    for row in current.sources
                    if row.value is not None
                )
            )
        except SourceCapacity:
            links = None
            candidate = source.value
    changed = candidate != source.value
    if changed:
        if current.revision == SQLITE_INTEGER_MAX:
            raise SourceConflict()
        await store.advance(connection)
    await connection.execute(
        "UPDATE external_sources SET definition_json=?,revision=revision+1,"
        "checked_at=?,check_ok=?,updated_at=? WHERE id=?",
        (
            candidate.model_dump_json(),
            to_timestamp(now),
            links is not None,
            to_timestamp(now) if changed else to_timestamp(source.updated_at),
            identifier,
        ),
    )
    return links is not None
