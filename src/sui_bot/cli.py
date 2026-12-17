"""Maintenance entry point; no implicit network or service startup."""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from sui_bot.catalog.markers.importing import MarkerSource, import_markers
from sui_bot.config import load_settings
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.monitoring.tracking import initialize as initialize_monitoring
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate


async def initialize(config_path: Path) -> None:
    settings = load_settings(config_path)
    database = Database(settings.database)
    await migrate(database)
    data = json.loads(settings.content_file.read_text(encoding="utf-8"))
    resources = {
        key: RichText(value["text"], tuple(Entity.from_dict(e) for e in value.get("entities", [])))
        for key, value in data.items()
    }
    await ContentRepository(database).seed(resources)
    await initialize_monitoring(database, now=datetime.now(UTC))


async def import_commercial_markers(config_path: Path, source_path: Path) -> None:
    settings = load_settings(config_path)
    source = MarkerSource.read(source_path, directory=config_path.resolve(strict=True).parent)
    result = await import_markers(Database(settings.database), source, now=datetime.now(UTC))
    print(json.dumps({"created": result.created, "existing": result.existing}))


def main() -> None:
    parser = argparse.ArgumentParser(description="S-UI Node Bot maintenance")
    parser.add_argument("command", choices=["initialize", "import-commercial-markers"])
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--source", type=Path)
    arguments = parser.parse_args()
    if arguments.command == "initialize":
        if arguments.source is not None:
            parser.error("--source is only valid for import-commercial-markers")
        asyncio.run(initialize(arguments.config))
    else:
        if arguments.source is None:
            parser.error("import-commercial-markers requires --source")
        asyncio.run(import_commercial_markers(arguments.config, arguments.source))
