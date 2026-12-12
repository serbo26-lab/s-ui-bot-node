"""Public-message display receipts are actor-specific and never implied by reads."""

from datetime import datetime

import aiosqlite

from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.models import Actor, TicketUnavailable, positive
from sui_bot.support.queries import ticket

UNSEEN_SQL = """(SELECT COUNT(*) FROM support_messages m
    WHERE m.ticket_id=t.id AND m.sender_role=? AND m.sender_user_id<>?
    AND NOT EXISTS(SELECT 1 FROM support_message_views v
        WHERE v.actor_id=? AND v.message_id=m.id))"""


def unseen_parameters(actor: Actor) -> tuple[str, int, int]:
    return ("user" if actor.administrator else "admin", actor.user_id, actor.user_id)


async def unseen(connection: aiosqlite.Connection, actor: Actor, ticket_id: int) -> int:
    await ticket(connection, actor, ticket_id)
    async with connection.execute(
        "SELECT " + UNSEEN_SQL + " FROM support_tickets t WHERE t.id=?",
        (*unseen_parameters(actor), ticket_id),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise TicketUnavailable()
    return int(row[0])


async def record(
    connection: aiosqlite.Connection,
    actor: Actor,
    ticket_id: int,
    message_ids: tuple[int, ...],
    now: datetime,
) -> int:
    if len(message_ids) > 12:
        raise ValueError("At most one displayed history page can be recorded")
    for identifier in message_ids:
        positive(identifier)
    await ticket(connection, actor, ticket_id)
    if not message_ids:
        return 0
    identifiers = set(message_ids)
    placeholders = ",".join("?" for _ in identifiers)
    async with connection.execute(
        "SELECT id FROM support_messages WHERE ticket_id=? AND is_note=0 "
        "AND id IN (" + placeholders + ")",
        (ticket_id, *identifiers),
    ) as cursor:
        permitted = {row[0] for row in await cursor.fetchall()}
    if permitted != identifiers:
        raise TicketUnavailable()
    async with connection.executemany(
        "INSERT INTO support_message_views(actor_id,ticket_id,message_id,displayed_at) "
        "VALUES(?,?,?,?) ON CONFLICT(actor_id,message_id) DO NOTHING",
        [(actor.user_id, ticket_id, identifier, to_timestamp(now)) for identifier in identifiers],
    ) as cursor:
        return cursor.rowcount
