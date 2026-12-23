"""Bot-local profile labels. Never use a subscription URL or its tail as a label."""

import re
from dataclasses import dataclass
from hashlib import sha256

import aiosqlite

from sui_bot.integrations.panel.native.models import NativeClient

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS profile_labels (
    scope TEXT PRIMARY KEY, pattern TEXT NOT NULL, revision INTEGER NOT NULL) STRICT""",
    """CREATE TABLE IF NOT EXISTS profile_label_receipts (
    panel TEXT NOT NULL, client INTEGER NOT NULL, created INTEGER NOT NULL,
    identity TEXT NOT NULL, label TEXT NOT NULL, PRIMARY KEY(panel,client)) STRICT""",
    """CREATE TRIGGER IF NOT EXISTS forget_profile_label AFTER DELETE ON catalog_offers
    BEGIN DELETE FROM profile_labels WHERE scope='plan:'||OLD.key; END""",
)


def valid(pattern: str) -> bool:
    return (
        1 <= len(pattern) <= 100
        and pattern.isprintable()
        and bool(re.fullmatch(r"(?:[^{}]|\{tariff\}|\{suffix\})+", pattern))
    )


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


@dataclass(frozen=True)
class Label:
    scope: str
    title: str
    pattern: str
    revision: int

    def render(self, name: str) -> str:
        values = {"{tariff}": " ".join(self.title.split()), "{suffix}": digest(name)[:4].upper()}
        return re.sub(r"\{tariff\}|\{suffix\}", lambda m: values[m[0]], self.pattern)[:256]


async def read(conn: aiosqlite.Connection, scope: str) -> Label:
    if scope == "trial":
        titles = await conn.execute_fetchall(
            "SELECT text FROM content WHERE key='remark.trial' AND deleted=0"
        )
        title = next((str(r[0]) for r in titles), "")
    else:
        titles = await conn.execute_fetchall(
            "SELECT title FROM catalog_offers WHERE key=?", (scope.removeprefix("plan:"),)
        )
        title = next((str(r[0]) for r in titles), "")
    rows = await conn.execute_fetchall(
        "SELECT pattern,revision FROM profile_labels WHERE scope=?", (scope,)
    )
    return next((Label(scope, title, r[0], r[1]) for r in rows), Label(scope, title, "", 0))


async def save(conn: aiosqlite.Connection, label: Label, pattern: str) -> bool:
    if (
        not label.title
        or await read(conn, label.scope) != label
        or (pattern and not valid(pattern))
    ):
        return False
    await conn.execute(
        "INSERT INTO profile_labels VALUES(?,?,1) ON CONFLICT(scope) "
        "DO UPDATE SET pattern=excluded.pattern, revision=revision+1",
        (label.scope, pattern),
    )
    return True


async def automatic(conn: aiosqlite.Connection, panel: str, card: NativeClient) -> bool:
    if not card.remark:
        return True
    return bool(
        await conn.execute_fetchall(
            "SELECT 1 FROM profile_label_receipts WHERE panel=? AND client=? "
            "AND created=? AND identity=? AND label=?",
            (panel, card.id, card.created_at, digest(card.name), card.remark),
        )
    )


async def remember(
    conn: aiosqlite.Connection, panel: str, card: NativeClient, label: str | None
) -> None:
    if label is not None and card.remark == label:
        await conn.execute(
            "INSERT OR REPLACE INTO profile_label_receipts VALUES(?,?,?,?,?)",
            (panel, card.id, card.created_at, digest(card.name), label),
        )


async def desired(
    conn: aiosqlite.Connection, scope: str, name: str, panel: str, card: NativeClient | None = None
) -> str | None:
    label = await read(conn, scope)
    if not label.title or (card and not await automatic(conn, panel, card)):
        return None
    if not label.pattern and not (card and card.remark):
        return None
    return label.render(name)
