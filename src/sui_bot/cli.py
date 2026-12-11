"""Maintenance entry point; no implicit network or service startup."""

import argparse
import asyncio
import json
from pathlib import Path

from sui_bot.config import load_settings
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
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


def main() -> None:
    parser = argparse.ArgumentParser(description="S-UI Node Bot maintenance")
    parser.add_argument("command", choices=["initialize"])
    parser.add_argument("--config", required=True, type=Path)
    arguments = parser.parse_args()
    asyncio.run(initialize(arguments.config))
