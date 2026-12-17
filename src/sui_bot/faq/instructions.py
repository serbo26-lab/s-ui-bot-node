"""Ordered subscription shortcuts into the same FAQ with ancestor visibility."""

from dataclasses import dataclass

from sui_bot.faq.models import FaqInvalid
from sui_bot.faq.queries import changing, get_entry, revision
from sui_bot.storage.database import Database

SCHEMA = (
    """CREATE TABLE subscription_instructions (
        entry_id INTEGER PRIMARY KEY REFERENCES faq_entries(id) ON DELETE CASCADE
            CHECK(entry_id>0),
        position INTEGER NOT NULL UNIQUE CHECK(position>=0)
    )""",
    """CREATE TRIGGER instruction_page BEFORE UPDATE OF url ON faq_entries
        WHEN NEW.url IS NOT NULL AND EXISTS(
            SELECT 1 FROM subscription_instructions WHERE entry_id=NEW.id)
        BEGIN SELECT RAISE(ABORT,'Remove instruction before converting a page'); END""",
)

KEYS = (
    "connect",
    "device_ios",
    "device_android",
    "device_androidtv",
    "device_macos",
    "device_windows",
    "payment",
    "referrals",
    "connections",
    "restricted",
    "router",
    "problems",
    "proxy",
    "about",
)

PAGES = """WITH RECURSIVE tree(id,visible) AS (
    SELECT 0,1 UNION ALL SELECT e.id, t.visible AND e.enabled FROM faq_entries e
    JOIN tree t ON t.id=e.parent_id WHERE e.url IS NULL
) SELECT t.id,c.text,t.visible FROM tree t JOIN faq_entries e ON e.id=t.id
    JOIN content c ON c.key=e.title_key AND c.deleted=0
    JOIN content b ON b.key=e.body_key AND b.deleted=0 WHERE t.id>0"""


@dataclass(frozen=True)
class Pages:
    revision: int
    titles: dict[int, str]
    visible: frozenset[int]
    selected: tuple[int, ...]
    bindings: dict[str, int | None]


async def snapshot(db: Database) -> Pages:
    async with db.connect() as conn:
        await conn.execute("BEGIN")
        async with conn.execute(PAGES + " ORDER BY t.id") as c:
            rows = await c.fetchall()
        async with conn.execute(
            "SELECT entry_id FROM subscription_instructions ORDER BY position"
        ) as c:
            ordered = await c.fetchall()
        async with conn.execute(
            "SELECT route_key,entry_id FROM faq_routes ORDER BY route_key"
        ) as c:
            routes = await c.fetchall()
        return Pages(
            await revision(conn),
            {r[0]: r[1] for r in rows},
            frozenset(r[0] for r in rows if r[2]),
            tuple(r[0] for r in ordered),
            {**dict.fromkeys(KEYS), **{r[0]: r[1] for r in routes}},
        )


async def published(db: Database) -> dict[int, str]:
    async with (
        db.connect() as conn,
        conn.execute(
            "SELECT id,text FROM (" + PAGES + ") JOIN subscription_instructions i "
            "ON id=i.entry_id WHERE visible ORDER BY i.position"
        ) as cur,
    ):
        return {r[0]: r[1] for r in await cur.fetchall()}


async def replace(db: Database, ids: tuple[int, ...], expected: int) -> None:
    if len(set(ids)) != len(ids) or 0 in ids:
        raise FaqInvalid()
    async with changing(db, expected) as conn:
        for identifier in ids:
            if (await get_entry(conn, identifier, hidden=True)).url is not None:
                raise FaqInvalid()
        await conn.execute("DELETE FROM subscription_instructions")
        await conn.executemany(
            "INSERT INTO subscription_instructions VALUES(?,?)",
            [(key, i) for i, key in enumerate(ids)],
        )
