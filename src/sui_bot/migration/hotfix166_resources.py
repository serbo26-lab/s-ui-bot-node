"""Translate existing source metadata and retain legacy reminder outcomes."""

import json
import sqlite3

from sui_bot.migration.exchange import Proxy, Reminder, Source
from sui_bot.migration.hotfix166_payments import moment, observed, proof
from sui_bot.reminders.models import Stage

STAGES = dict(zip(("3d", "2d", "1d", "12h", "expired"), Stage, strict=True))


def proxies(db: sqlite3.Connection) -> tuple[Proxy, ...]:
    return tuple(
        Proxy.model_validate(
            {
                "id": row["id"],
                "created": observed(row["created_at"]),
                "updated": observed(row["updated_at"]),
                "value": {
                    "title": row["title"],
                    "url": row["url"],
                    "enabled": bool(row["enabled"]),
                    "mode": "public" if row["public_access"] else "inherit",
                },
            }
        )
        for row in db.execute("SELECT * FROM telegram_proxies ORDER BY sort_order,id")
    )


def sources(db: sqlite3.Connection, aliases: dict[str, str]) -> tuple[Source, ...]:
    result = []
    for row in db.execute("SELECT * FROM external_sources WHERE deleted=0 ORDER BY id"):
        links = tuple(
            {"type": link["type"], "uri": link["uri"]} for link in json.loads(row["source_json"])
        )
        assigned = tuple(dict.fromkeys(aliases[key] for key in json.loads(row["tariff_keys_json"])))
        result.append(
            Source.model_validate(
                {
                    "id": row["id"],
                    "created": observed(row["created_at"]),
                    "updated": observed(row["updated_at"]),
                    "checked_at": moment(row["checked_at"]),
                    "check_ok": None if row["check_ok"] is None else bool(row["check_ok"]),
                    "value": {
                        "name": row["name"],
                        "kind": row["kind"],
                        "enabled": bool(row["enabled"]),
                        "source_url": row["source_url"] or None,
                        "links": links,
                        "delivery": "sub" if links and links[0]["type"] == "sub" else "links",
                        "assignment": {"trial": bool(row["trial"]), "offer_keys": assigned},
                    },
                }
            )
        )
    return tuple(result)


def marks(db: sqlite3.Connection) -> tuple[Reminder, ...]:
    return tuple(
        Reminder(
            client=row["client_id"],
            owner=row["user_id"],
            expiry=row["expiry_at"],
            stage=STAGES[row["reminder_stage"]],
            result="delivered",
            at=observed(row["sent_at"]),
        )
        for row in db.execute(
            "SELECT * FROM reminder_deliveries_v2 WHERE subscription_type='paid' "
            "AND delivery_status='sent' AND sent_at IS NOT NULL AND expiry_at>0 ORDER BY id"
        )
    )


def reminder_archive(db: sqlite3.Connection) -> tuple[dict[str, object], ...]:
    result: list[dict[str, object]] = []
    for kind, table, column in (
        ("run", "reminder_runs_v2", "run_at"),
        ("delivery", "reminder_deliveries_v2", "last_attempt_at"),
    ):
        for row in db.execute("SELECT * FROM " + table + " ORDER BY id"):
            payload = dict(row)
            result.append(
                {
                    "kind": kind,
                    "id": row["id"],
                    "at": observed(row[column]),
                    "digest": proof(json.dumps(payload, sort_keys=True)),
                    "payload": payload,
                }
            )
    return tuple(result)
