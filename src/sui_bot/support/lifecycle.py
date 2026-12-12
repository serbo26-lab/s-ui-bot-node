"""Explicit close/reopen and race-safe automatic closure after a public admin reply."""

from datetime import datetime

import aiosqlite

from sui_bot.identifiers import positive
from sui_bot.storage.timestamps import from_timestamp, to_timestamp
from sui_bot.support import messages
from sui_bot.support.models import Actor, Ticket, TicketConflict, TicketRule
from sui_bot.support.policy import USER_COOLDOWN, USER_RESPONSE_TIMEOUT
from sui_bot.support.queries import active_id, ticket


async def current_revision(
    connection: aiosqlite.Connection, actor: Actor, ticket_id: int, expected_revision: int
) -> Ticket:
    positive(expected_revision)
    current = await ticket(connection, actor, ticket_id)
    if current.revision != expected_revision:
        raise TicketConflict()
    return current


async def close(
    connection: aiosqlite.Connection,
    actor: Actor,
    ticket_id: int,
    expected_revision: int,
    now: datetime,
) -> Ticket:
    current = await current_revision(connection, actor, ticket_id, expected_revision)
    if current.status == "closed":
        raise TicketRule("ticket_closed")
    timestamp = to_timestamp(now)
    await connection.execute(
        "UPDATE support_tickets SET status='closed',waiting_for='closed',closed_at=?,updated_at=?,"
        "revision=revision+1 WHERE id=?",
        (timestamp, timestamp, ticket_id),
    )
    kind = "closed_by_admin" if actor.administrator else "closed_by_user"
    await messages.event(connection, ticket_id, kind, actor.user_id, timestamp)
    return await ticket(connection, actor, ticket_id)


async def reopen(
    connection: aiosqlite.Connection,
    actor: Actor,
    ticket_id: int,
    expected_revision: int,
    now: datetime,
) -> Ticket:
    current = await current_revision(connection, actor, ticket_id, expected_revision)
    if current.status != "closed":
        raise TicketRule("ticket_not_closed")
    if await active_id(connection, current.user_id) is not None:
        raise TicketRule("active_ticket")
    timestamp = to_timestamp(now)
    last = to_timestamp(current.last_user_reopen_at) if current.last_user_reopen_at else None
    if not actor.administrator and last is not None and timestamp < last + USER_COOLDOWN:
        raise TicketRule("reopen_cooldown", retry_at=from_timestamp(last + USER_COOLDOWN))
    await connection.execute(
        "UPDATE support_tickets SET status='open',waiting_for='admin',closed_at=NULL,"
        "updated_at=?,last_admin_reply_at=NULL,last_user_reopen_at=?,"
        "revision=revision+1 WHERE id=?",
        (timestamp, last if actor.administrator else timestamp, ticket_id),
    )
    kind = "reopened_by_admin" if actor.administrator else "reopened_by_user"
    await messages.event(connection, ticket_id, kind, actor.user_id, timestamp)
    return await ticket(connection, actor, ticket_id)


async def auto_close(
    connection: aiosqlite.Connection, now: datetime, limit: int
) -> tuple[int, ...]:
    if type(limit) is not int or not 1 <= limit <= 128:
        raise ValueError("Automatic support closure batch must be between 1 and 128")
    timestamp = to_timestamp(now)
    async with connection.execute(
        "SELECT id FROM support_tickets WHERE status='answered' AND waiting_for='user' "
        "AND last_admin_reply_at<=? ORDER BY last_admin_reply_at,id LIMIT ?",
        (timestamp - USER_RESPONSE_TIMEOUT, limit),
    ) as cursor:
        identifiers = tuple(row[0] for row in await cursor.fetchall())
    for ticket_id in identifiers:
        await connection.execute(
            "UPDATE support_tickets SET status='closed',waiting_for='closed',closed_at=?,"
            "updated_at=?,revision=revision+1 WHERE id=?",
            (timestamp, timestamp, ticket_id),
        )
        cursor = await connection.execute(
            "INSERT INTO support_messages(ticket_id,sender_user_id,sender_role,message_text,"
            "content_type,created_at) VALUES(?,0,'system','support.event.auto_closed','system',?)",
            (ticket_id, timestamp),
        )
        if cursor.lastrowid is None:
            raise RuntimeError("Support system message insertion returned no identity")
        await messages.event(connection, ticket_id, "auto_closed_waiting_user", 0, timestamp)
        await connection.execute(
            "INSERT INTO support_delivery_intents(ticket_id,message_id,audience,kind,created_at) "
            "VALUES(?,?,'owner','auto_close',?)",
            (ticket_id, cursor.lastrowid, timestamp),
        )
    return identifiers
