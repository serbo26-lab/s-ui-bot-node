"""Preserve legacy FAQ hierarchy and ordered support attachments."""

import json
import sqlite3
from collections import defaultdict

from sui_bot.content.models import RichText
from sui_bot.migration.exchange import Copy, Question, Ticket
from sui_bot.migration.hotfix166_payments import moment, observed
from sui_bot.support.media import decode_album


def tickets(db: sqlite3.Connection) -> tuple[Ticket, ...]:
    history: dict[int, list[dict[str, object]]] = defaultdict(list)
    replies: dict[int, float] = {}
    for row in db.execute("SELECT * FROM support_messages ORDER BY created_at,id"):
        key = row["ticket_id"]
        role = "note" if row["is_note"] else row["sender_role"]
        if role == "admin":
            replies[key] = row["created_at"]
        message = {
            "id": row["id"],
            "sender": row["sender_user_id"],
            "role": role,
            "text": row["message_text"],
            "kind": row["content_type"],
            "file_id": row["file_id"],
            "file_name": row["file_name"],
            "mime_type": row["mime_type"],
            "at": observed(row["created_at"]),
        }
        if row["content_type"] == "media_group":
            parts = decode_album(row["file_id"], RichText(row["message_text"]))
            message.update(
                kind="album",
                text="",
                file_id=None,
                file_name=None,
                mime_type=None,
                album=tuple(
                    {
                        "type": part.kind,
                        "file_id": part.file_id,
                        "file_name": part.file_name,
                        "mime_type": part.mime_type,
                        "caption_text": part.caption.text,
                        "caption_entities": [entity.to_dict() for entity in part.caption.entities],
                    }
                    for part in parts
                ),
            )
        history[key].append(message)
    result = []
    for row in db.execute("SELECT * FROM support_tickets ORDER BY id"):
        key = row["id"]
        result.append(
            Ticket.model_validate(
                {
                    "id": key,
                    "customer": row["user_id"],
                    "username": row["username"],
                    "status": row["status"],
                    "waiting_for": row["waiting_for"],
                    "subject": row["subject"],
                    "created": observed(row["created_at"]),
                    "updated": observed(row["updated_at"]),
                    "closed": moment(row["closed_at"]),
                    "reopened": moment(row["last_user_reopen_at"]),
                    "replied": moment(replies.get(key)),
                    "messages": tuple(history.pop(key, ())),
                }
            )
        )
    if history:
        raise ValueError("Support messages are missing their ticket")
    return tuple(result)


def faq(db: sqlite3.Connection) -> tuple[list[Copy], tuple[Question, ...], dict[str, int]]:
    slots: list[Copy] = []
    nodes: list[Question] = []
    by_parent: dict[int | None, list[sqlite3.Row]] = defaultdict(list)
    rows = db.execute("SELECT * FROM user_faq_sections ORDER BY sort_order,id").fetchall()
    for row in rows:
        by_parent[row["parent_id"]].append(row)
    roots = list(reversed(by_parent[None]))
    while roots:
        row = roots.pop()
        key = row["id"]
        title, body = f"faq.import.{key}.title", f"faq.import.{key}.body"
        slots.extend(
            [
                Copy(key=title, text=row["title"]),
                Copy(
                    key=body,
                    text=row["body"],
                    entities=tuple(json.loads(row["body_entities_json"])),
                ),
            ]
        )
        nodes.append(
            Question(
                id=key,
                parent=row["parent_id"] or 0,
                title_key=title,
                body_key=body,
                enabled=bool(row["enabled"]),
                url=row["url"] or None,
                created=observed(row["created_at"]),
                updated=observed(row["updated_at"]),
            )
        )
        roots.extend(reversed(by_parent[key]))
    if len(nodes) != len(rows):
        raise ValueError("Unreachable FAQ entries")
    settings = dict(
        db.execute("SELECT key,value FROM app_settings WHERE key LIKE 'user_faq_main_%'")
    )
    if "user_faq_main_text" in settings:
        slots.append(
            Copy(
                key="faq.root.body",
                text=settings["user_faq_main_text"],
                entities=tuple(json.loads(settings.get("user_faq_main_entities_json", "[]"))),
            )
        )
    routes = dict(db.execute("SELECT route_key,section_id FROM user_faq_routes ORDER BY route_key"))
    return slots, tuple(nodes), routes
