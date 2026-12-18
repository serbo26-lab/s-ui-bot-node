"""Maintenance entry point; no implicit network or service startup."""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from sui_bot.catalog.markers.importing import MarkerSource, import_markers
from sui_bot.config import Settings, load_settings
from sui_bot.content.defaults import Changes, synchronize
from sui_bot.migration.exchange import Package
from sui_bot.migration.stage import require_active, stage
from sui_bot.monitoring.tracking import initialize as initialize_monitoring
from sui_bot.service import private_arguments, private_logging
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate

CANDIDATE_FILENAME = "candidate.sqlite"


async def initialize(config_path: Path) -> None:
    await prepare(load_settings(config_path))


async def prepare(settings: Settings) -> Changes:
    database = Database(settings.database)
    await migrate(database)
    await require_active(database)
    changes = await synchronize(database, settings.content_file)
    await initialize_monitoring(database, now=datetime.now(UTC))
    return changes


async def import_commercial_markers(config_path: Path, source_path: Path) -> None:
    settings = load_settings(config_path)
    source = MarkerSource.read(source_path, directory=config_path.resolve(strict=True).parent)
    result = await import_markers(Database(settings.database), source, now=datetime.now(UTC))
    print(json.dumps({"created": result.created, "existing": result.existing}))


def run_service(path: Path) -> None:
    import os

    from sui_bot.prototype.runtime import serve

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
    target = root / CANDIDATE_FILENAME if arguments.command == "stage" else None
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


def inspect_panel(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> None:
    from sui_bot.migration.inspection import inspect_candidate

    if arguments.source:
        parser.error("Unexpected source")
    try:
        print(json.dumps(asyncio.run(inspect_candidate(arguments.config)), sort_keys=True))
    except Exception:
        parser.error("Inspection failed. Check isolated candidate and native read configuration.")


def offline_source(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> None:
    from sui_bot.migration.activation import approve
    from sui_bot.migration.exchange import load
    from sui_bot.migration.hotfix166 import extract

    root = Path.cwd().resolve(strict=True)
    if (
        not arguments.source
        or not arguments.sha256
        or not arguments.destination
        or arguments.config
    ):
        parser.error("Provide source, sha256 and destination in the private rehearsal directory.")
    try:
        if arguments.command == "approve-stage":
            if arguments.destination.absolute() != root / CANDIDATE_FILENAME:
                raise ValueError("Unexpected candidate path")
            asyncio.run(
                approve(root, arguments.source, arguments.sha256, root / CANDIDATE_FILENAME)
            )
            return
        if not arguments.mapping or not arguments.mapping_sha256:
            raise ValueError("Missing versioned settings and tariff mapping")
        dest = arguments.destination.absolute()
        if (
            dest.parent != root
            or arguments.source.absolute().parent != root
            or dest.is_symlink()
            or dest.suffix != ".json"
        ):
            raise ValueError("Invalid source or destination")
        mapping = load(root, arguments.mapping, arguments.mapping_sha256)
        converted = extract(arguments.source, arguments.sha256, mapping)
        encoded = converted.model_dump_json().encode("utf-8")
        if len(encoded) > 64 * 1024 * 1024:
            raise ValueError("Exchange exceeds supported stage size")
        import hashlib
        import os

        with os.fdopen(os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
            stream.write(encoded)
        print(json.dumps({"sha256": hashlib.sha256(encoded).hexdigest()}))
    except Exception:
        parser.error("Offline operation rejected. Verify detached sources and reviewed mappings.")


def reconcile_transfer(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> None:
    from sui_bot.catalog.binding.recovery import run

    extra = (
        arguments.source,
        arguments.destination,
        arguments.mapping,
        arguments.mapping_sha256,
    )
    if arguments.config is None or arguments.item is None or any(extra):
        parser.error("Provide config, item and optionally a reviewed digest.")
    print(json.dumps(asyncio.run(run(arguments.config, arguments.item, arguments.sha256))))


def main() -> None:
    with private_logging("Maintenance stopped. Check configuration and private input files."):
        dispatch()


def dispatch() -> None:
    parser = argparse.ArgumentParser(description="S-UI Node Bot maintenance", exit_on_error=False)
    parser.add_argument(
        "command",
        choices=[
            "initialize",
            "sync-content",
            "serve",
            "import-commercial-markers",
            "stage",
            "inspect-export",
            "inspect-native",
            "reconcile-transfer",
            "export-schema",
            "export-hotfix166",
            "approve-stage",
        ],
    )
    parser.add_argument("--config", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--mapping", type=Path)
    parser.add_argument("--mapping-sha256")
    parser.add_argument("--item", type=int)
    arguments = private_arguments(parser)
    if arguments.command == "reconcile-transfer":
        reconcile_transfer(parser, arguments)
        return
    if arguments.item is not None:
        parser.error("Unexpected item")
    maintenance(parser, arguments)


def maintenance(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> None:
    if arguments.command == "export-schema":
        print(json.dumps(Package.model_json_schema()))
        return
    if arguments.command in ("stage", "inspect-export"):
        rehearse(parser, arguments)
        return
    if arguments.command in ("export-hotfix166", "approve-stage"):
        offline_source(parser, arguments)
        return
    if arguments.config is None or arguments.destination or arguments.sha256:
        parser.error("Expected configuration")
    if arguments.command == "inspect-native":
        inspect_panel(parser, arguments)
        return
    if arguments.source is not None and arguments.command in {"serve", "sync-content"}:
        parser.error("Unexpected source")
    run_configured(parser, arguments)


def run_configured(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> None:
    if arguments.command == "serve":
        run_service(arguments.config)
        return
    if arguments.command == "sync-content":
        result = asyncio.run(prepare(load_settings(arguments.config)))
        print(json.dumps(result.report(), sort_keys=True))
        return
    if arguments.command == "initialize":
        if arguments.source is not None:
            parser.error("--source is only valid for import-commercial-markers")
        asyncio.run(initialize(arguments.config))
    else:
        if arguments.source is None:
            parser.error("import-commercial-markers requires --source")
        asyncio.run(import_commercial_markers(arguments.config, arguments.source))
