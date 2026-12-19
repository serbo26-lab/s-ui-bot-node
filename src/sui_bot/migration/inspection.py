"""Non-activating native inventory for a closed staged database and an isolated panel."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite

from sui_bot.config import load_settings
from sui_bot.external_sources.audit import preview
from sui_bot.external_sources.impact import InspectionInventory
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.migration.audit import audit
from sui_bot.migration.stage import checked_destination, replay
from sui_bot.service import protected
from sui_bot.storage.database import Database


class StagedRead(Database):
    @asynccontextmanager
    async def connect(self) -> AsyncIterator[aiosqlite.Connection]:
        async with aiosqlite.connect(self.path.as_uri() + "?mode=ro&immutable=1", uri=True) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA trusted_schema=OFF")
            await conn.execute("PRAGMA query_only=ON")
            yield conn


async def checkpoint(db: StagedRead) -> tuple[dict[str, int], bytes]:
    async with (
        db.connect() as conn,
        conn.execute("SELECT digest FROM migration_checkpoint") as cursor,
    ):
        row = await cursor.fetchone()
        if not row:
            raise ValueError("Missing import")
    return await asyncio.to_thread(replay, db.path, row[0])


async def inspect_candidate(config: Path) -> dict[str, object]:
    settings = load_settings(config)
    root = Path.cwd().resolve(strict=True)
    if settings.panel is None or settings.database != root / "candidate.sqlite":
        raise ValueError("An isolated candidate and native panel are required")
    protected(settings.panel.token_file)
    protected(settings.database)
    db = StagedRead(checked_destination(root, settings.database))
    before = await checkpoint(db)
    async with asyncio.timeout(300), NativePanelClient(settings.panel) as panel:
        observed = InspectionInventory()
        inventory = await audit(db, panel, settings.panel.key, inventory=observed)
        sources = await preview(
            db,
            panel,
            settings.panel.key,
            datetime.now(UTC),
            settings.source_trust,
            inventory=observed,
        )
        final = await audit(db, panel, settings.panel.key, inventory=observed)
        if inventory != final or before != await checkpoint(db):
            raise ValueError("Unstable inventory")
    return {
        "inventory": asdict(inventory),
        "links": asdict(sources),
        "rehearsal_digest": before[1].hex(),
        "cutover_allowed": False,
    }
