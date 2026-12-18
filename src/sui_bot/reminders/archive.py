"""Read historical reminder results without creating delivery attempts."""

import json
from dataclasses import dataclass, field

import aiosqlite


@dataclass(frozen=True)
class ArchiveRow:
    kind: str
    legacy_id: int
    observed_at: int
    details: dict[str, object] = field(repr=False)


async def page(
    conn: aiosqlite.Connection, requested: int
) -> tuple[int, int, int, tuple[ArchiveRow, ...]]:
    async with conn.execute("SELECT COUNT(*) FROM historical_reminder_events") as cur:
        found = await cur.fetchone()
        total = found[0] if found else 0
    pages = max(1, (total + 7) // 8)
    selected = min(requested, pages - 1)
    async with conn.execute(
        "SELECT kind,legacy_id,observed_at,record FROM historical_reminder_events "
        "ORDER BY observed_at DESC,kind,legacy_id DESC LIMIT 8 OFFSET ?",
        (selected * 8,),
    ) as cur:
        rows = tuple(
            ArchiveRow(row[0], row[1], row[2], json.loads(row[3])) for row in await cur.fetchall()
        )
    return selected, pages, total, rows
