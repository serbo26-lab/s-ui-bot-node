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


def parse(data: bytes) -> Content:
    raw = json.loads(data)
    if not isinstance(raw, dict) or any(
        not isinstance(item, dict) or not isinstance(item.get("entities", []), list)
        for item in raw.values()
    ):
        raise ValueError("Invalid content resource")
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
    path = bundle if bundle.is_file() else root.parents[1] / "resources/prototype.ru.json"
    values = parse(path.read_bytes())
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
    overrides: set[str]


async def snapshot(conn: aiosqlite.Connection) -> Snapshot:
    rows = await conn.execute_fetchall(
        "SELECT c.*,d.digest,d.revision AS managed FROM content c "
        "LEFT JOIN content_defaults d ON d.key=c.key"
    )
    pending = await conn.execute_fetchall(
        "SELECT content_key FROM content_edit_forms WHERE phase IN ('input','preview')"
    )
    imported = await conn.execute_fetchall("SELECT 1 FROM migration_checkpoint")
    sources = await conn.execute_fetchall("SELECT key,source_digest FROM content_custom_sources")
    published = set(history().get("$bundles", []))
    overrides = {key for key, digest in sources if digest not in published}
    return Snapshot({r["key"]: r for r in rows}, {r[0] for r in pending}, bool(imported), overrides)


def action(state: Snapshot, key: str, target: RichText) -> str:
    row = state.rows.get(key)
    if row is None:
        return "added"
    if row["deleted"]:
        return "deleted"
    if not row["text"].strip():
        return "empty"
    try:
        if not isinstance(json.loads(row["entities_json"]), list):
            return "review"
        old = decode_text(row["text"], row["entities_json"])
    except TypeError, KeyError, ValueError, AttributeError:
        return "review"
    if old == target:
        return "review" if key in stock() and target != stock()[key] else "unchanged"
    if key in state.editing:
        return "draft"
    if target != stock().get(key):
        return "review"
    return provenance(state, key, old)


def provenance(state: Snapshot, key: str, old: RichText) -> str:
    row = state.rows[key]
    if key in state.overrides:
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


def reference(key: str) -> str:
    return key if key in stock() else "sha256:" + hashlib.sha256(key.encode()).hexdigest()


def unmanaged(state: Snapshot, values: Content, changes: Changes) -> None:
    # Legacy deployments may contain tenant-specific keys. A digest lets
    # the owner find the row locally without logging its name or content.
    for key in sorted(state.rows.keys() - values.keys()):
        row = state.rows[key]
        if row["deleted"]:
            changes.counts["deleted"] += 1
        elif not row["text"].strip():
            changes.counts["empty"] += 1
        else:
            changes.counts["unmanaged"] += 1
            changes.review.append(reference(key))


async def remember_custom_sources(
    conn: aiosqlite.Connection,
    values: Content,
    digest: str,
    changes: Changes,
) -> None:
    """An explicit file override can equal an obsolete default, including its entities."""
    overrides = [(key, digest) for key, value in values.items() if value != stock().get(key)]
    if not overrides:
        return
    await conn.executemany(
        "INSERT INTO content_custom_sources(key,source_digest) VALUES(?,?) "
        "ON CONFLICT(key,source_digest) DO NOTHING",
        overrides,
    )
    reviewed = set(changes.review)
    for key, _ in overrides:
        name = reference(key)
        if name not in reviewed:
            changes.review.append(name)


async def synchronize(database: Database, resource: Path) -> Changes:
    """Compare inside the same writer transaction that invalidates stale editor revisions."""
    raw = resource.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    archived = digest in history().get("$bundles", [])
    values = stock() if archived else stock() | parse(raw)
    changes = Changes()
    async with database.transaction() as conn:
        state = await snapshot(conn)
        unmanaged(state, values, changes)
        writes, stamps = [], []
        for key, target in values.items():
            decision = action(state, key, target)
            changes.counts[decision] += 1
            if decision in {"review", "draft"}:
                changes.review.append(reference(key))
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
        await remember_custom_sources(conn, values, digest, changes)
    return changes
