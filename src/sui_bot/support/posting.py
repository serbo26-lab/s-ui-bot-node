"""Atomic creation/reply gates, immutable payloads and durable notification intent."""

from datetime import datetime

import aiosqlite

from sui_bot.storage.timestamps import from_timestamp, to_timestamp
from sui_bot.support import messages, receipts
from sui_bot.support.models import Actor, Payload, Receipt, Role, TicketRule
from sui_bot.support.policy import USER_COOLDOWN
from sui_bot.support.queries import active_id, ticket


async def create(
    connection: aiosqlite.Connection,
    actor: Actor,
    subject: str,
    payload: Payload,
    source_key: str,
    username: str | None,
    now: datetime,
) -> Receipt:
    if not subject.strip():
        raise ValueError("A support subject must not be empty")
    fingerprint = receipts.request_hash("create", actor, subject, payload)
    previous = await receipts.replay(connection, actor, source_key, fingerprint)
    if previous is not None:
        return previous
    await creation_allowed(connection, actor.user_id, now)
    timestamp = to_timestamp(now)
    cursor = await connection.execute(
        "INSERT INTO support_tickets(user_id,username,status,waiting_for,subject,"
        "created_at,updated_at) "
        "VALUES(?,?,'open','admin',?,?,?)",
        (actor.user_id, username, subject, timestamp, timestamp),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("Support ticket insertion returned no identity")
    ticket_id = cursor.lastrowid
    message_id = await messages.append(connection, ticket_id, actor, "user", payload, timestamp)
    await messages.event(connection, ticket_id, "created", actor.user_id, timestamp)
    await messages.notify(
        connection, ticket_id, message_id, administrator=False, timestamp=timestamp
    )
    return await receipts.save(connection, actor, source_key, fingerprint, ticket_id, message_id)


async def creation_allowed(connection: aiosqlite.Connection, user_id: int, now: datetime) -> None:
    if await active_id(connection, user_id) is not None:
        raise TicketRule("active_ticket")
    timestamp = to_timestamp(now)
    async with connection.execute(
        "SELECT MAX(created_at) FROM support_tickets WHERE user_id=?", (user_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is not None and row[0] is not None and timestamp < row[0] + USER_COOLDOWN:
        raise TicketRule("creation_cooldown", retry_at=from_timestamp(row[0] + USER_COOLDOWN))


async def reply(
    connection: aiosqlite.Connection,
    actor: Actor,
    ticket_id: int,
    payload: Payload,
    source_key: str,
    note: bool,
    now: datetime,
) -> Receipt:
    current = await ticket(connection, actor, ticket_id)
    if type(note) is not bool:
        raise ValueError("An explicit note flag is required")
    if note and (not actor.administrator or payload.content_type != "text"):
        raise TicketRule("note_not_allowed")
    role: Role = "user" if actor.user_id == current.user_id else "admin"
    if note:
        role = "note"
    fingerprint = receipts.request_hash("reply", actor, ticket_id, payload, role=role)
    previous = await receipts.replay(connection, actor, source_key, fingerprint)
    if previous is not None:
        return previous
    if current.status == "closed" and not note:
        raise TicketRule("ticket_closed")
    timestamp = to_timestamp(now)
    message_id = await messages.append(connection, ticket_id, actor, role, payload, timestamp)
    if note:
        await connection.execute(
            "UPDATE support_tickets SET revision=revision+1 WHERE id=?", (ticket_id,)
        )
    else:
        status, waiting_for = ("answered", "user") if role == "admin" else ("open", "admin")
        await connection.execute(
            "UPDATE support_tickets SET status=?,waiting_for=?,updated_at=?,last_admin_reply_at=?,"
            "revision=revision+1 WHERE id=?",
            (status, waiting_for, timestamp, timestamp if role == "admin" else None, ticket_id),
        )
        await messages.notify(
            connection, ticket_id, message_id, administrator=role == "admin", timestamp=timestamp
        )
    return await receipts.save(connection, actor, source_key, fingerprint, ticket_id, message_id)
