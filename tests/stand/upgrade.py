"""Offline v48 and v50 to v70 rehearsals. Run with the pinned predecessor on PYTHONPATH."""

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

START = len(MIGRATIONS)
TARGET = 70

TABLES = (
    "schema_migrations",
    "customers",
    "commercial_orders",
    "paid_order_obligations",
    "payment_receipts",
    "catalog_plan_markers",
    "catalog_periods",
    "content",
    "trial_grants",
    "trial_endings",
    "catalog_native_group_bindings",
)
if START == 50:
    TABLES += ("commercial_access_applications",)


def snapshot(file: Path):
    with closing(sqlite3.connect(file)) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()
        return {table: set(connection.execute("SELECT * FROM " + table)) for table in TABLES}


def verify_upgrade(file: Path, original):
    current = snapshot(file)
    assert len(current["schema_migrations"]) == TARGET
    for table, rows in original.items():
        assert rows <= current[table], table
    with closing(sqlite3.connect(file)) as connection:
        for table in (
            "telegram_delivery_jobs",
            "referral_contributions",
            "service_corrections",
            "issued_trial_identity",
            "trial_pruning",
            "native_edit_receipts",
            "refund_rechecks",
            "recovery_rechecks",
        ):
            assert connection.execute("SELECT 1 FROM " + table).fetchone() is None, table
    return current


async def populate(root: Path, applied: bool) -> Path:
    # Construct the predecessor state with its own code, migrations and SQL guards.
    if START == 48:
        from tests.trial_fixtures import issuance

        settings = await issuance.__wrapped__(root)
        await settings.service.issue(100)
    else:
        from tests.test_native_paid_application import (
            catalog,
            checkout,
            fund,
            order_for,
            service_for,
        )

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
    assert len(original["schema_migrations"]) == START
    if START == 48:
        assert len(original["trial_grants"]) == 1
        assert not original["commercial_orders"]
        scenario = "issued trial"
    else:
        assert len(original["commercial_orders"]) == 1
        assert len(original["payment_receipts"]) == 1
        assert len(original["commercial_access_applications"]) == int(applied)
        scenario = "applied order" if applied else "funded order"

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
    print(f"Schema {START} to {TARGET} verified twice with {scenario}")


async def main() -> None:
    if not __debug__ or START not in {48, 50} or len(sys.argv) != 2:
        raise SystemExit("Use the pinned v48 or v50 interpreter and specify a trusted wheel CLI")
    executable = Path(sys.argv[1]).resolve(strict=True)
    scenarios = (False,) if START == 48 else (False, True)
    for applied in scenarios:
        with tempfile.TemporaryDirectory() as work:
            await rehearse(Path(work), applied, executable)


if __name__ == "__main__":
    asyncio.run(main())
