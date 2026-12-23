"""Build only disposable offline candidates and publish with exclusive file creation."""

import hashlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path

import aiosqlite

from sui_bot.migration import business, content, local_inbounds
from sui_bot.migration.exchange import Package, load
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate


async def validate(conn: aiosqlite.Connection) -> None:
    async with conn.execute("PRAGMA foreign_key_check") as cur:
        if await cur.fetchone():
            raise ValueError("Dangling records")
    async with conn.execute("PRAGMA integrity_check") as cur:
        row = await cur.fetchone()
        if not row or row[0] != "ok":
            raise ValueError("Inconsistent database")


async def populate(db: Database, data: Package, digest: str) -> dict[str, int]:
    await migrate(db)
    async with db.transaction() as conn:
        await business.people(conn, data)
        await business.catalog(conn, data)
        await local_inbounds.restore(conn, data)
        await business.finances(conn, data)
        await business.reminders(conn, data)
        await content.interface(conn, data)
        await content.support(conn, data)
        await content.sources(conn, data)
        await validate(conn)
        report = {}
        for table in (
            "customers",
            "catalog_offers",
            "catalog_plan_markers",
            "catalog_periods",
            "local_selections",
            "selected_listeners",
            "historical_orders",
            "historical_reminder_marks",
            "historical_reminder_events",
            "referral_bindings",
            "referral_contributions",
            "referral_reversals",
            "content",
            "faq_entries",
            "subscription_instructions",
            "support_tickets",
            "support_messages",
            "telegram_proxies",
            "external_sources",
            "trial_grants",
            "payment_receipts",
            "telegram_delivery_jobs",
        ):
            async with conn.execute(f"SELECT count(*) FROM {table}") as cur:
                row = await cur.fetchone()
                if not row:
                    raise ValueError("Cannot reconcile table")
                report[table] = row[0]
        async with conn.execute("SELECT count(*) FROM historical_orders WHERE unresolved=1") as cur:
            row = await cur.fetchone()
            if not row:
                raise ValueError("Missing financial reconciliation")
            report["unresolved_orders"] = row[0]
        live = [o for o in data.orders if o.provider != "test_stars"]
        report.update(
            excluded_stars=len(data.orders) - len(live),
            excluded_trials=data.excluded_trials,
            verified_minor=sum(o.verified_minor or 0 for o in live),
            verified_orders=sum(o.verified_at is not None for o in live),
            manual_orders=sum(o.manual_at is not None for o in live),
            applied_orders=sum(o.applied_at is not None for o in live),
            refunded_orders=sum(o.refunded_at is not None for o in live),
            free_changes=sum(
                o.kind == "change"
                and o.applied_at is not None
                and o.charge is not None
                and o.charge.amount_minor == 0
                for o in live
            ),
            pending_application=sum(
                o.applied_at is None
                and (o.manual_at is not None or o.verified_at is not None)
                and (
                    not o.refunded_minor
                    or o.refunded_minor != (o.received_minor or o.verified_minor)
                )
                for o in live
            ),
            refunded_minor=sum(o.refunded_minor or 0 for o in live),
            unmapped=sum(data.unmapped.values()),
            media_recheck=sum(msg.kind != "text" for t in data.tickets for msg in t.messages),
            cutover_allowed=0,
        )
        if any(report[k] for k in ("trial_grants", "payment_receipts", "telegram_delivery_jobs")):
            raise ValueError("Unexpected working state")
        await conn.execute(
            "INSERT INTO migration_checkpoint VALUES(1,?,?,?,?)",
            (digest, data.source_schema, data.source_archive, json.dumps(report, sort_keys=True)),
        )
    return report


def dump_record(statement: str) -> bytes:
    """Frame one logical SQL record identically for inspection and locked activation."""
    return statement.encode("utf-8") + b"\x00"


def replay(path: Path, digest: str) -> tuple[dict[str, int], bytes]:
    conn = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        conn.execute("PRAGMA trusted_schema=OFF")
        rows = conn.execute("SELECT version,checksum FROM schema_migrations ORDER BY version")
        if list(rows) != [(m.version, m.checksum) for m in MIGRATIONS]:
            raise ValueError("Wrong destination schema")
        record = conn.execute("SELECT digest,report FROM migration_checkpoint").fetchone()
        if (
            not record
            or record[0] != digest
            or conn.execute("PRAGMA foreign_key_check").fetchone()
            or conn.execute("PRAGMA integrity_check").fetchone() != ("ok",)
        ):
            raise ValueError("Existing import differs")
        report: dict[str, int] = json.loads(record[1])
        fingerprint = hashlib.sha256()
        for statement in conn.iterdump():
            fingerprint.update(dump_record(statement))
        return report, fingerprint.digest()
    finally:
        conn.close()


def checked_destination(root: Path, destination: Path) -> Path:
    selected = root / destination.name
    if destination.absolute() != selected or selected.is_symlink() or selected.parent != root:
        raise ValueError("Invalid stage location")
    for suffix in ("-wal", "-shm", "-journal"):
        if os.path.lexists(str(selected) + suffix):
            raise ValueError("Active or uncheckpointed file")
    if selected.exists() and (not selected.is_file() or selected.stat().st_nlink != 1):
        raise ValueError("Invalid stage target")
    return selected


async def stage(
    directory: Path, source: Path, digest: str, destination: Path | None
) -> dict[str, int]:
    root = directory.resolve(strict=True)
    data = load(root, source, digest)
    if destination is not None:
        destination = checked_destination(root, destination)
    with tempfile.TemporaryDirectory(dir=root) as run:
        candidate = Path(run) / "stage.sqlite"
        report = await populate(Database(candidate), data, digest)
        candidate.chmod(0o600)
        checked = replay(candidate, digest)
        if checked[0] != report:
            raise ValueError("Restart verification failed")
        if destination is not None:
            if destination.exists():
                if replay(destination, digest) != checked:
                    raise ValueError("Staged data was changed")
            else:
                os.link(candidate, destination)
        return report


async def require_active(db: Database) -> None:
    async with (
        db.connect() as conn,
        conn.execute(
            "SELECT 1 FROM migration_checkpoint c WHERE NOT EXISTS ("
            "SELECT 1 FROM migration_activation a WHERE a.export_digest=c.digest)"
        ) as cur,
    ):
        if await cur.fetchone():
            raise RuntimeError("An offline rehearsal cannot start workers or Telegram intake")
