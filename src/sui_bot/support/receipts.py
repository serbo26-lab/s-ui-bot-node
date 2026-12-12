"""Incoming-message identity guards, distinct from Telegram display navigation."""

import hashlib
import json

import aiosqlite

from sui_bot.identifiers import positive
from sui_bot.support.models import Actor, Payload, Receipt, TicketConflict


def telegram_source(chat_id: int, message_id: int) -> str:
    positive(chat_id)
    positive(message_id)
    return f"telegram:{chat_id}:{message_id}"


def request_hash(
    kind: str, actor: Actor, subject_or_ticket: str | int, payload: Payload, *, role: str = "user"
) -> str:
    body = {
        "kind": kind,
        "actor": actor.user_id,
        "target": subject_or_ticket,
        "role": role,
        "text": payload.body.text,
        "entities": [entity.to_dict() for entity in payload.body.entities],
        "content_type": payload.content_type,
        "file_id": payload.file_id,
        "file_name": payload.file_name,
        "mime_type": payload.mime_type,
    }
    return hashlib.sha256(
        json.dumps(
            body, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


async def replay(
    connection: aiosqlite.Connection, actor: Actor, source_key: str, fingerprint: str
) -> Receipt | None:
    if not source_key or len(source_key) > 256 or any(ord(char) < 32 for char in source_key):
        raise ValueError("Invalid support source message reference")
    async with connection.execute(
        "SELECT * FROM support_inputs WHERE actor_id=? AND source_key=?",
        (actor.user_id, source_key),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    if row["request_hash"] != fingerprint:
        raise TicketConflict()
    return Receipt(row["ticket_id"], row["message_id"], replayed=True)


async def save(
    connection: aiosqlite.Connection,
    actor: Actor,
    source_key: str,
    fingerprint: str,
    ticket_id: int,
    message_id: int,
) -> Receipt:
    await connection.execute(
        "INSERT INTO support_inputs(actor_id,source_key,request_hash,ticket_id,message_id) "
        "VALUES(?,?,?,?,?)",
        (actor.user_id, source_key, fingerprint, ticket_id, message_id),
    )
    return Receipt(ticket_id, message_id, replayed=False)
