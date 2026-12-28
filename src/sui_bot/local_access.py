"""Independent listener selections for each commercial offer and the trial."""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import aiosqlite

from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.integrations.panel.native.listeners import Inventory
from sui_bot.storage.database import Database

SCHEMA = (
    """CREATE TABLE local_selections(
    panel TEXT NOT NULL,scope TEXT NOT NULL,revision INTEGER NOT NULL,
    PRIMARY KEY(panel,scope)) STRICT""",
    """CREATE TABLE selected_listeners(
    panel TEXT NOT NULL,scope TEXT NOT NULL,listener INTEGER NOT NULL,
    kind TEXT NOT NULL,tag TEXT NOT NULL,
    PRIMARY KEY(panel,scope,listener),
    FOREIGN KEY(panel,scope) REFERENCES local_selections(panel,scope) ON DELETE CASCADE) STRICT""",
    """CREATE TRIGGER forget_local_selection AFTER DELETE ON catalog_offers
    BEGIN DELETE FROM local_selections WHERE scope='plan:'||OLD.key; END""",
)


@runtime_checkable
class Reader(Protocol):
    async def listeners(self) -> Inventory: ...


@dataclass(frozen=True)
class Selection:
    revision: int
    items: dict[int, tuple[str, str]]


async def read(conn: aiosqlite.Connection, panel: str, scope: str) -> Selection:
    rows = await conn.execute_fetchall(
        "SELECT revision FROM local_selections WHERE panel=? AND scope=?", (panel, scope)
    )
    revision = next((int(r[0]) for r in rows), 0)
    items = await conn.execute_fetchall(
        "SELECT listener,kind,tag FROM selected_listeners WHERE panel=? AND scope=? "
        "ORDER BY listener",
        (panel, scope),
    )
    return Selection(revision, {r[0]: (r[1], r[2]) for r in items})


async def save(
    conn: aiosqlite.Connection,
    panel: str,
    scope: str,
    revision: int,
    items: dict[int, tuple[str, str]],
) -> None:
    if (await read(conn, panel, scope)).revision != revision:
        raise GroupUnavailable()
    await conn.execute(
        "INSERT INTO local_selections VALUES(?,?,1) ON CONFLICT(panel,scope) "
        "DO UPDATE SET revision=revision+1",
        (panel, scope),
    )
    await conn.execute("DELETE FROM selected_listeners WHERE panel=? AND scope=?", (panel, scope))
    await conn.executemany(
        "INSERT INTO selected_listeners VALUES(?,?,?,?,?)",
        [(panel, scope, i, *pair) for i, pair in items.items()],
    )


async def resolve(
    db: Database, reader: object, panel: str, scope: str, *, nodes_ready: bool = False
) -> list[int] | None:
    async with db.connect() as conn:
        selection = await read(conn, panel, scope)
    if not selection.revision:
        return None
    if not selection.items:
        return []
    if not isinstance(reader, Reader):
        raise GroupUnavailable()
    inventory = await reader.listeners()
    supported = inventory.supported()
    enabled = []
    for identifier, pair in selection.items.items():
        listener = supported.get(identifier)
        if listener is None or (listener.type, listener.tag) != pair:
            raise GroupUnavailable()
        if listener.enable:
            enabled.append(identifier)
        elif not nodes_ready:
            raise GroupUnavailable()
    return sorted(enabled)
