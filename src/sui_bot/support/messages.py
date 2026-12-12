"""Persist original text/entity and attachment metadata without downloading files."""

import aiosqlite

from sui_bot.content.codec import encode_entities
from sui_bot.support.models import Actor, Payload, Role


async def append(
    connection: aiosqlite.Connection,
    ticket_id: int,
    actor: Actor,
    role: Role,
    payload: Payload,
    timestamp: int,
) -> int:
    cursor = await connection.execute(
        "INSERT INTO support_messages(ticket_id,sender_user_id,sender_role,message_text,"
        "entities_json,is_note,content_type,file_id,file_name,mime_type,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            ticket_id,
            actor.user_id,
            role,
            payload.body.text,
            encode_entities(payload.body),
            role == "note",
            payload.content_type,
            payload.file_id,
            payload.file_name,
            payload.mime_type,
            timestamp,
        ),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("Support message insertion returned no identity")
    return cursor.lastrowid


async def notify(
    connection: aiosqlite.Connection,
    ticket_id: int,
    message_id: int,
    *,
    administrator: bool,
    timestamp: int,
) -> None:
    await connection.execute(
        "INSERT INTO support_delivery_intents(ticket_id,message_id,audience,kind,created_at) "
        "VALUES(?,?,?,'message',?)",
        (ticket_id, message_id, "owner" if administrator else "administrators", timestamp),
    )


async def event(
    connection: aiosqlite.Connection, ticket_id: int, kind: str, actor_id: int, timestamp: int
) -> None:
    await connection.execute(
        "INSERT INTO support_events(ticket_id,kind,actor_id,created_at) VALUES(?,?,?,?)",
        (ticket_id, kind, actor_id, timestamp),
    )
