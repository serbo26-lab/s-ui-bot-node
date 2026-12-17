"""Maintenance entry point; no implicit network or service startup."""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from sui_bot.catalog.markers.importing import MarkerSource, import_markers
from sui_bot.config import Settings, load_settings
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.migration.exchange import Package
from sui_bot.migration.stage import require_active, stage
from sui_bot.monitoring.tracking import initialize as initialize_monitoring
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate


async def initialize(config_path: Path) -> None:
    await prepare(load_settings(config_path))


async def prepare(settings: Settings) -> None:
    database = Database(settings.database)
    await migrate(database)
    await require_active(database)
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


def run_service(path: Path) -> None:
    import os

    from sui_bot.prototype.runtime import serve
    from sui_bot.service import private_logging

    private_logging()
    os.umask(0o077)
    try:
        asyncio.run(serve(path))
    except Exception:
        raise SystemExit(
            "Service stopped. Check local ownership, private files and integrations."
        ) from None


def rehearse(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> None:
    if (
        not arguments.source
        or not arguments.sha256
        or arguments.config
        or bool(arguments.destination) != (arguments.command == "stage")
    ):
        parser.error("Provide source and sha256. Only stage requires destination.")
    root = Path.cwd().resolve(strict=True)
    target = root / "candidate.sqlite" if arguments.command == "stage" else None
    if target and arguments.destination not in (target, Path(target.name)):
        parser.error("Stage only writes candidate.sqlite in the working directory")
    try:
        print(
            json.dumps(
                asyncio.run(
                    stage(
                        root,
                        arguments.source,
                        arguments.sha256,
                        target,
                    )
                ),
                sort_keys=True,
            )
        )
    except Exception:
        parser.error("Package rejected. Check inputs against the exchange schema.")
    return


def inspect_panel(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> None:
    from sui_bot.migration.inspection import inspect_candidate
    from sui_bot.service import private_logging

    if arguments.source:
        parser.error("Unexpected source")
    private_logging()
    try:
        print(json.dumps(asyncio.run(inspect_candidate(arguments.config)), sort_keys=True))
    except Exception:
        parser.error("Inspection failed. Check isolated candidate and native read configuration.")
    return


def main() -> None:
    parser = argparse.ArgumentParser(description="S-UI Node Bot maintenance")
    parser.add_argument(
        "command",
        choices=[
            "initialize",
            "serve",
            "import-commercial-markers",
            "stage",
            "inspect-export",
            "inspect-native",
            "export-schema",
        ],
    )
    parser.add_argument("--config", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--source", type=Path)
    arguments = parser.parse_args()
    if arguments.command == "export-schema":
        print(json.dumps(Package.model_json_schema()))
        return
    if arguments.command in ("stage", "inspect-export"):
        rehearse(parser, arguments)
        return
    if arguments.config is None or arguments.destination or arguments.sha256:
        parser.error("Expected configuration")
    if arguments.command == "inspect-native":
        inspect_panel(parser, arguments)
        return
    if arguments.command == "serve":
        if arguments.source is not None:
            parser.error("Unexpected source")
        run_service(arguments.config)
        return
    if arguments.command == "initialize":
        if arguments.source is not None:
            parser.error("--source is only valid for import-commercial-markers")
        asyncio.run(initialize(arguments.config))
    else:
        if arguments.source is None:
            parser.error("import-commercial-markers requires --source")
        asyncio.run(import_commercial_markers(arguments.config, arguments.source))
