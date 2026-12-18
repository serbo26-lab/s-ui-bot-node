"""Atomic upgrades of proven stock content. Never copy a deployment's text into a report."""

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import aiosqlite

from sui_bot.content.codec import decode_text, encode_entities
from sui_bot.content.models import RichText
from sui_bot.content.templates import TEMPLATES
from sui_bot.storage.database import Database

SCHEMA = (
    """CREATE TABLE content_defaults(
        key TEXT PRIMARY KEY REFERENCES content(key) ON DELETE CASCADE,
        revision INTEGER NOT NULL CHECK(revision>0),
        digest TEXT NOT NULL CHECK(length(digest)=64)
    ) STRICT""",
)

Content = dict[str, RichText]


def fingerprint(value: RichText) -> str:
    fields = [value.text, [e.to_dict() for e in value.entities]]
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def read(path: Path) -> Content:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        key: decode_text(item["text"], json.dumps(item.get("entities", [])))
        for key, item in raw.items()
    }


@cache
def history() -> dict[str, list[str]]:
    return dict(json.loads(Path(__file__).with_name("defaults.v63.json").read_bytes()))


@cache
def stock() -> Content:
    root = Path(__file__).resolve().parents[1]
    bundle = root / "resources" / "ru.json"
    values = read(bundle if bundle.is_file() else root.parents[1] / "resources/prototype.ru.json")
    for key, value in values.items():
        if key in TEMPLATES and value.text:
            TEMPLATES[key].validate(value)
    return values


@dataclass
class Changes:
    counts: Counter[str] = field(default_factory=Counter)
    review: list[str] = field(default_factory=list)

    def report(self) -> dict[str, Any]:
        return {"checked": self.counts.total(), "counts": dict(self.counts), "review": self.review}


@dataclass(frozen=True)
class Snapshot:
    rows: dict[str, aiosqlite.Row]
    editing: set[str]
    imported: bool


async def snapshot(conn: aiosqlite.Connection) -> Snapshot:
    rows = await conn.execute_fetchall(
        "SELECT c.*,d.digest,d.revision AS managed FROM content c "
        "LEFT JOIN content_defaults d ON d.key=c.key"
    )
    pending = await conn.execute_fetchall(
        "SELECT content_key FROM content_edit_forms WHERE phase IN ('input','preview')"
    )
    imported = await conn.execute_fetchall("SELECT 1 FROM migration_checkpoint")
    return Snapshot({r["key"]: r for r in rows}, {r[0] for r in pending}, bool(imported))


def action(state: Snapshot, key: str, target: RichText) -> str:
    row = state.rows.get(key)
    if row is None:
        return "added"
    if row["deleted"]:
        return "deleted"
    if not row["text"].strip():
        return "empty"
    try:
        old = decode_text(row["text"], row["entities_json"])
    except TypeError, KeyError, ValueError, AttributeError:
        return "review"
    if old == target:
        return "unchanged"
    if key in state.editing:
        return "draft"
    if target != stock().get(key):
        return "review"
    if row["managed"] is not None:
        if row["revision"] != row["managed"]:
            return "edited"
        return "updated" if fingerprint(old) == row["digest"] else "review"
    if row["revision"] != 1:
        return "edited"
    if state.imported or fingerprint(old) not in history().get(key, []):
        return "review"
    return "updated"


async def synchronize(database: Database, resource: Path) -> Changes:
    """Compare inside the same writer transaction that invalidates stale editor revisions."""
    configured = read(resource)
    values = stock() | configured
    changes = Changes()
    async with database.transaction() as conn:
        state = await snapshot(conn)
        writes, stamps = [], []
        for key, target in values.items():
            decision = action(state, key, target)
            changes.counts[decision] += 1
            if decision in {"review", "draft"} and key in stock():
                changes.review.append(key)
            if decision not in {"added", "updated"}:
                continue
            revision = state.rows[key]["revision"] + 1 if decision == "updated" else 1
            writes.append((key, target.text, encode_entities(target), revision))
            if target == stock().get(key):
                stamps.append((key, revision, fingerprint(target)))
        if writes:
            await conn.executemany(
                "INSERT INTO content(key,text,entities_json,revision) VALUES(?,?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET text=excluded.text,"
                "entities_json=excluded.entities_json,revision=excluded.revision",
                writes,
            )
            await conn.executemany(
                "INSERT INTO content_defaults(key,revision,digest) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET revision=excluded.revision,digest=excluded.digest",
                stamps,
            )
    return changes
