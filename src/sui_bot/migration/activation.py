"""Accept a reviewed, settled candidate without copying or writing panel data."""

import asyncio
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import aiosqlite
from pydantic import BaseModel, ConfigDict

from sui_bot.migration.exchange import Digest
from sui_bot.migration.stage import checked_destination, dump_record, replay
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp


class Approval(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["activate-business-v1"]
    export_digest: Digest
    rehearsal_digest: Digest
    native_comparison_digest: Digest
    media_checked: bool


def check_native_review(root: Path, approval: Approval) -> None:
    path = root / "native-review.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing native comparison")
    with path.open("rb") as stream:
        raw = stream.read(16385)
    if len(raw) > 16384 or hashlib.sha256(raw).hexdigest() != approval.native_comparison_digest:
        raise ValueError("Native comparison digest does not match")
    comparison = json.loads(raw)
    # A recognized TGID may belong to a person who has never contacted the bot.
    # Native membership must not depend on prior local registration.
    faults = ("wrong_group", "changed_groups", "unready")
    if comparison["rehearsal_digest"] != approval.rehearsal_digest or any(
        comparison["inventory"][key] != 0 for key in faults
    ):
        raise ValueError("Native comparison still has unresolved discrepancies")


def read_approval(root: Path, source: Path, digest: str) -> Approval:
    selected = root.resolve(strict=True) / "approval.json"
    if source.is_symlink() or source.absolute() != selected:
        raise ValueError("Approval file must be in the private rehearsal directory")
    with selected.open("rb") as stream:
        raw = stream.read(8193)
    if len(raw) > 8192 or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Approval file digest does not match")
    approval = Approval.model_validate_json(raw)
    check_native_review(root, approval)
    return approval


async def verify_locked_snapshot(conn: aiosqlite.Connection, expected: bytes) -> None:
    # A writer may have changed a business row after read-only inspection
    # without changing the saved checkpoint. Recheck under BEGIN IMMEDIATE.
    await conn.execute("PRAGMA trusted_schema=OFF")
    fingerprint = hashlib.sha256()
    async for statement in conn.iterdump():
        fingerprint.update(dump_record(statement))
    if fingerprint.digest() != expected:
        raise ValueError("Candidate contents changed before activation")


async def approve(root: Path, source: Path, digest: str, destination: Path) -> None:
    approval = await asyncio.to_thread(read_approval, root, source, digest)
    selected = checked_destination(root, destination)
    report, verified = await asyncio.to_thread(replay, selected, approval.export_digest)
    if approval.rehearsal_digest != verified.hex() or any(
        report[key] for key in ("unresolved_orders", "unmapped", "pending_application")
    ):
        raise ValueError("Rehearsal has unresolved records or does not match approval")
    if report["media_recheck"] and not approval.media_checked:
        raise ValueError("Attachment identity has not been verified")
    db = Database(selected)
    async with db.transaction() as conn:
        await verify_locked_snapshot(conn, verified)
        async with conn.execute(
            "SELECT digest,report FROM migration_checkpoint WHERE singleton=1"
        ) as cur:
            row = await cur.fetchone()
        if not row or row[0] != approval.export_digest or json.loads(row[1]) != report:
            raise ValueError("Candidate checkpoint changed")
        await conn.execute(
            "INSERT INTO migration_activation VALUES(1,?,?,?)",
            (approval.export_digest, digest, to_timestamp(datetime.now(UTC))),
        )
