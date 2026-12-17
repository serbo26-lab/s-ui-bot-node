"""Offline v50 to v60 rehearsal. Run with the pinned predecessor on PYTHONPATH."""

import asyncio
import json
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.storage.migrations import MIGRATIONS
from tests.test_native_paid_application import catalog, checkout, fund, order_for, service_for

TABLES = (
    "schema_migrations",
    "customers",
    "commercial_orders",
    "commercial_access_applications",
    "paid_order_obligations",
    "payment_receipts",
    "catalog_plan_markers",
    "catalog_periods",
    "content",
)


def snapshot(file: Path):
    with closing(sqlite3.connect(file)) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()
        return {table: set(connection.execute("SELECT * FROM " + table)) for table in TABLES}


def verify_upgrade(file: Path, original):
    current = snapshot(file)
    assert len(current["schema_migrations"]) == 60
    for table, rows in original.items():
        assert rows <= current[table], table
    with closing(sqlite3.connect(file)) as connection:
        for table in ("telegram_delivery_jobs", "referral_contributions", "service_corrections"):
            assert connection.execute("SELECT 1 FROM " + table).fetchone() is None, table
    return current


async def populate(root: Path, applied: bool) -> Path:
    # Construct the predecessor state with its own code, migrations and SQL guards.
    settings = await catalog.__wrapped__(root)
    env = await checkout.__wrapped__(settings)
    order = await order_for(env)
    await fund(env, order)
    if applied:
        _, service = service_for(env)
        result = await service.run(order.id, order.customer_ref)
        assert result.phase == "applied"
    await ContentRepository(settings.database).seed(
        {"welcome": RichText("Override"), "information.body": RichText("")}
    )
    return settings.database.path


async def rehearse(root: Path, applied: bool, executable: Path) -> None:
    file = await populate(root, applied)
    backup = root / "snapshot.sqlite"
    with closing(sqlite3.connect(file)) as source, closing(sqlite3.connect(backup)) as saved:
        source.backup(saved)
    original = snapshot(backup)
    assert len(original["schema_migrations"]) == 50
    assert len(original["commercial_orders"]) == 1
    assert len(original["payment_receipts"]) == 1
    assert len(original["commercial_access_applications"]) == int(applied)

    resource = Path(__file__).resolve().parents[2] / "resources" / "prototype.ru.json"
    config = root / "settings.toml"
    config.write_text(
        f"database={json.dumps(str(file))}\n"
        f"content_file={json.dumps(str(resource))}\n"
        "[telegram]\nexpected_bot_id=123456789\nadministrators=[1]\n"
        f"token_file={json.dumps(str(root / 'unused'))}\n"
    )
    runs = []
    for _ in range(2):
        subprocess.run(
            [executable, "initialize", "--config", config],
            check=True,
            cwd=root,
            env={"SUI_BOT_CONFIG_DIRECTORY": str(root), "TMPDIR": str(root)},
            timeout=60,
        )
        runs.append(verify_upgrade(file, original))
    assert runs[0] == runs[1]
    assert snapshot(backup) == original
    print("Schema 50 to 60 verified twice with", "applied" if applied else "funded", "order")


async def main() -> None:
    if not __debug__ or len(MIGRATIONS) != 50 or len(sys.argv) != 2:
        raise SystemExit(
            "Use the pinned v50 development interpreter and specify a trusted wheel CLI"
        )
    executable = Path(sys.argv[1]).resolve(strict=True)
    for applied in (False, True):
        with tempfile.TemporaryDirectory() as work:
            await rehearse(Path(work), applied, executable)


if __name__ == "__main__":
    asyncio.run(main())
