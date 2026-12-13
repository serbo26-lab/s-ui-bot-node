"""Transaction-local information changes share one compare-and-swap revision."""

from uuid import uuid4

import aiosqlite
from pydantic import TypeAdapter

from sui_bot.identifiers import SQLITE_INTEGER_MAX, positive
from sui_bot.information.models import (
    MAX_LINKS,
    Information,
    InformationConflict,
    InformationSettings,
    InformationUnavailable,
    Link,
    LinkId,
    LinkValue,
    Visibility,
)

IDENTIFIER = TypeAdapter(LinkId)


async def settings(connection: aiosqlite.Connection) -> InformationSettings:
    async with connection.execute("SELECT * FROM information_settings WHERE singleton=1") as cur:
        settings = await cur.fetchone()
    if settings is None:
        raise InformationUnavailable()
    return InformationSettings(
        settings["revision"],
        Visibility(
            enabled=bool(settings["enabled"]), feedback_enabled=bool(settings["feedback_enabled"])
        ),
    )


async def snapshot(connection: aiosqlite.Connection) -> Information:
    configuration = await settings(connection)
    async with connection.execute(
        "SELECT * FROM information_links ORDER BY position,id LIMIT ?", (MAX_LINKS + 1,)
    ) as cur:
        rows = list(await cur.fetchall())
    if len(rows) > MAX_LINKS:
        raise InformationUnavailable()
    return Information(
        configuration.revision,
        configuration.visibility,
        tuple(
            Link(
                row["id"],
                LinkValue(label=row["label"], url=row["url"], enabled=bool(row["enabled"])),
            )
            for row in rows
        ),
    )


async def require_revision(connection: aiosqlite.Connection, expected: int) -> Information:
    positive(expected)
    current = await snapshot(connection)
    if current.revision != expected or expected == SQLITE_INTEGER_MAX:
        raise InformationConflict()
    return current


async def advance(connection: aiosqlite.Connection) -> None:
    await connection.execute(
        "UPDATE information_settings SET revision=revision+1 WHERE singleton=1"
    )


async def configure(
    connection: aiosqlite.Connection, value: Visibility, *, expected_revision: int
) -> None:
    await require_revision(connection, expected_revision)
    await connection.execute(
        "UPDATE information_settings SET enabled=?,feedback_enabled=?,revision=revision+1 "
        "WHERE singleton=1",
        (value.enabled, value.feedback_enabled),
    )


async def add(connection: aiosqlite.Connection, value: LinkValue, *, expected_revision: int) -> str:
    current = await require_revision(connection, expected_revision)
    if len(current.links) >= MAX_LINKS:
        raise InformationUnavailable()
    identifier = uuid4().hex
    await connection.execute(
        "INSERT INTO information_links(id,label,url,enabled,position) VALUES(?,?,?,?,?)",
        (identifier, value.label, value.url, value.enabled, len(current.links)),
    )
    await advance(connection)
    return identifier


def selected(current: Information, identifier: str) -> Link:
    IDENTIFIER.validate_python(identifier)
    found = next((item for item in current.links if item.id == identifier), None)
    if found is None:
        raise InformationUnavailable()
    return found


async def edit(
    connection: aiosqlite.Connection, identifier: str, value: LinkValue, *, expected_revision: int
) -> None:
    selected(await require_revision(connection, expected_revision), identifier)
    await connection.execute(
        "UPDATE information_links SET label=?,url=?,enabled=? WHERE id=?",
        (value.label, value.url, value.enabled, identifier),
    )
    await advance(connection)


async def order(connection: aiosqlite.Connection, identifiers: list[str]) -> None:
    await connection.executemany(
        "UPDATE information_links SET position=? WHERE id=?", enumerate(identifiers)
    )
    await advance(connection)


async def remove(
    connection: aiosqlite.Connection, identifier: str, *, expected_revision: int
) -> None:
    current = await require_revision(connection, expected_revision)
    selected(current, identifier)
    await connection.execute("DELETE FROM information_links WHERE id=?", (identifier,))
    await order(connection, [item.id for item in current.links if item.id != identifier])


async def move(
    connection: aiosqlite.Connection, identifier: str, direction: int, *, expected_revision: int
) -> None:
    if type(direction) is not int or direction not in {-1, 1}:
        raise ValueError("A link moves one position up or down")
    current = await require_revision(connection, expected_revision)
    selected(current, identifier)
    identifiers = [item.id for item in current.links]
    index = identifiers.index(identifier)
    target = index + direction
    if not 0 <= target < len(identifiers):
        raise InformationUnavailable()
    identifiers[index], identifiers[target] = identifiers[target], identifiers[index]
    await order(connection, identifiers)
