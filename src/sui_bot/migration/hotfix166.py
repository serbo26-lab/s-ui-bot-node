"""Build a business exchange from a detached HOTFIX166 bot database."""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from sui_bot.migration.exchange import (
    Package,
)
from sui_bot.migration.hotfix166_content import faq, tickets
from sui_bot.migration.hotfix166_payments import proof, records
from sui_bot.migration.hotfix166_people import (
    link_qualifications,
    people,
    referrals,
    restriction_history,
)
from sui_bot.migration.hotfix166_resources import marks, proxies, reminder_archive, sources
from sui_bot.migration.local_inbounds import selections

SOURCE_TABLES = frozenset(
    {
        "bot_analytics_users",
        "payments",
        "payment_events",
        "referrals",
        "support_tickets",
        "support_messages",
        "app_settings",
        "tariff_overrides",
        "user_faq_sections",
        "user_faq_routes",
        "reminder_deliveries_v2",
        "reminder_runs_v2",
        "trials",
        "bot_user_blocks",
        "bot_user_block_events",
        "telegram_proxies",
        "external_sources",
    }
)


def fingerprint(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def detached(path: Path) -> Path:
    resolved = path.resolve(strict=True)
    if (
        path.is_symlink()
        or not resolved.is_file()
        or any(Path(str(resolved) + suffix).exists() for suffix in ("-wal", "-shm", "-journal"))
    ):
        raise ValueError("A detached checkpointed bot database is required")
    return resolved


def extract(path: Path, source_digest: str, settings: Package) -> Package:
    source = detached(path)
    if fingerprint(source) != source_digest:
        raise ValueError("Source database digest differs")
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Invalid source database")
        schema = [
            tuple(row)
            for row in db.execute(
                "SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name"
            )
        ]
        if not SOURCE_TABLES.issubset({name for kind, name, _, _ in schema if kind == "table"}):
            raise ValueError("The source schema does not match HOTFIX166")
        normalized = convert(db, settings)
    if fingerprint(detached(source)) != source_digest:
        raise ValueError("Source database changed during export")
    normalized.update(
        source_schema=proof(json.dumps(schema, separators=(",", ":"))),
        source_archive=source_digest,
    )
    return Package.model_validate(normalized)


def convert(db: sqlite3.Connection, settings: Package) -> dict[str, object]:
    result = selections(db, settings).model_dump()
    aliases = {alias: plan.key for plan in settings.plans for alias in plan.aliases}
    aliases.update({plan.key: plan.key for plan in settings.plans})
    orders = records(db, settings.orders, aliases)
    orders, unresolved_referrals = link_qualifications(db, orders)
    support = tickets(db)
    registered, invited = people(db), referrals(db)
    slots, nodes, routes = faq(db)
    copied = {slot.key: slot for slot in settings.copy_slots}
    copied.update({slot.key: slot for slot in slots})
    result.update(
        customers=registered,
        orders=orders,
        bindings=invited,
        restrictions=restriction_history(db),
        tickets=support,
        copy_slots=tuple(copied.values()),
        questions=nodes,
        routes=routes,
        reminder_marks=marks(db),
        excluded_trials=db.execute("SELECT COUNT(*) FROM trials").fetchone()[0],
        reminder_archive=reminder_archive(db),
        proxies=proxies(db),
        sources=sources(db, aliases),
        unmapped=(
            {**settings.unmapped, "referral_qualifications": unresolved_referrals}
            if unresolved_referrals
            else settings.unmapped
        ),
    )
    return result
