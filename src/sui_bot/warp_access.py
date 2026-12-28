"""Panel-scoped WARP selections and receipts for bot-added profiles."""

import json
from hashlib import sha256
from typing import Protocol, runtime_checkable

import aiosqlite

from sui_bot import local_access
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.integrations.panel.native.warp import Assignment
from sui_bot.storage.database import Database

SCHEMA = (
    """CREATE TABLE warp_policies(
    panel TEXT NOT NULL, scope TEXT NOT NULL, revision INTEGER NOT NULL,
    profiles TEXT NOT NULL CHECK(json_valid(profiles)), PRIMARY KEY(panel,scope)) STRICT""",
    """CREATE TRIGGER forget_warp_policy AFTER DELETE ON catalog_offers
    BEGIN DELETE FROM warp_policies WHERE scope='plan:'||OLD.key; END""",
    """CREATE TABLE warp_receipts(
    panel TEXT NOT NULL, client INTEGER NOT NULL, created INTEGER NOT NULL,
    identity TEXT NOT NULL, owned TEXT NOT NULL CHECK(json_valid(owned)),
    PRIMARY KEY(panel,client)) STRICT""",
)


@runtime_checkable
class Reader(Protocol):
    async def warp_profiles(self) -> dict[int, str]: ...


async def read(conn: aiosqlite.Connection, panel: str, scope: str) -> local_access.Selection:
    rows = await conn.execute_fetchall(
        "SELECT revision,profiles FROM warp_policies WHERE panel=? AND scope=?", (panel, scope)
    )
    row = next(iter(rows), None)
    if row is None:
        return local_access.Selection(0, {})
    revision, raw = row
    return local_access.Selection(revision, {i: ("warp", tag) for i, tag in json.loads(raw)})


async def save(
    conn: aiosqlite.Connection,
    panel: str,
    scope: str,
    revision: int,
    items: dict[int, tuple[str, str]],
) -> None:
    if (await read(conn, panel, scope)).revision != revision:
        raise GroupUnavailable()
    profiles = json.dumps([(i, items[i][1]) for i in sorted(items)])
    await conn.execute(
        "INSERT INTO warp_policies VALUES(?,?,1,?) ON CONFLICT(panel,scope) "
        "DO UPDATE SET profiles=excluded.profiles,revision=revision+1",
        (panel, scope, profiles),
    )


async def validate(
    database: Database, reader: object, key: str, scope: str
) -> local_access.Selection:
    async with database.connect() as conn:
        selected = await read(conn, key, scope)
    if selected.items:
        settings = getattr(reader, "settings", None)
        if not isinstance(reader, Reader) or not getattr(
            settings, "conditional_client_writes", False
        ):
            raise GroupUnavailable()
        profiles = await reader.warp_profiles()
        if any(profiles.get(i) != tag for i, (_, tag) in selected.items.items()):
            raise GroupUnavailable()
    return selected


def identity(panel: str, card: NativeClient) -> tuple[str, int, int, str]:
    return panel, card.id, card.created_at, sha256(card.name.encode()).hexdigest()


async def owned(conn: aiosqlite.Connection, panel: str, card: NativeClient) -> set[int]:
    rows = await conn.execute_fetchall(
        "SELECT owned FROM warp_receipts WHERE panel=? AND client=? AND created=? AND identity=?",
        identity(panel, card),
    )
    return next((set(json.loads(row[0])) for row in rows), set())


async def plan(
    conn: aiosqlite.Connection, panel: str, ids: list[int], card: NativeClient | None
) -> Assignment | None:
    previous = await owned(conn, panel, card) if card else set()
    if not ids and not previous:
        return None
    if card and (card.warp_profiles is None or not card.guarded_write):
        raise GroupUnavailable()
    before = sorted(card.warp_profiles or []) if card else []
    if len(set(before)) != len(before):
        raise GroupUnavailable()
    manual = set(before) - previous
    return Assignment(
        before=before,
        after=sorted(manual.union(ids)),
        prior_owned=sorted(previous.intersection(before)),
        owned=sorted(set(ids) - manual),
    )


async def desired(
    conn: aiosqlite.Connection,
    panel: str,
    scope: str,
    selection: local_access.Selection,
    card: NativeClient | None = None,
) -> Assignment | None:
    if await read(conn, panel, scope) != selection:
        raise GroupUnavailable()
    return await plan(conn, panel, sorted(selection.items), card)


async def remember(
    conn: aiosqlite.Connection, panel: str, card: NativeClient, change: Assignment | None
) -> None:
    if change is not None and change.matches(card.warp_profiles):
        await conn.execute(
            "INSERT OR REPLACE INTO warp_receipts VALUES(?,?,?,?,?)",
            (*identity(panel, card), json.dumps(change.owned)),
        )
