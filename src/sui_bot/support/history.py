"""One read snapshot for the ticket, current identity and owner-visible history."""

import aiosqlite

from sui_bot.identifiers import positive
from sui_bot.support.models import Actor, TicketHistory
from sui_bot.support.queries import message_from_row, ticket


async def page(
    connection: aiosqlite.Connection,
    actor: Actor,
    ticket_id: int,
    *,
    before: int | None,
    limit: int,
) -> TicketHistory:
    if type(limit) is not int or not 1 <= limit <= 12:
        raise ValueError("Support history page must be between 1 and 12")
    if before is not None:
        positive(before)
    current = await ticket(connection, actor, ticket_id)
    async with connection.execute(
        "SELECT username FROM customers WHERE telegram_id=?", (current.user_id,)
    ) as cursor:
        identity = await cursor.fetchone()
    where = "ticket_id=?" + ("" if actor.administrator else " AND is_note=0")
    newer = False
    if before is not None:
        # Keep the visibility predicate and the read transaction of this exact page.
        async with connection.execute(
            "SELECT 1 FROM support_messages WHERE " + where + " AND id>=? LIMIT 1",
            (ticket_id, before),
        ) as cursor:
            newer = await cursor.fetchone() is not None
    args = (ticket_id,) if before is None else (ticket_id, before)
    if before is not None:
        where += " AND id<?"
    async with connection.execute(
        "SELECT * FROM support_messages WHERE " + where + " ORDER BY id DESC LIMIT ?",
        (*args, limit + 1),
    ) as cursor:
        rows = list(await cursor.fetchall())
    return TicketHistory(
        current,
        tuple(message_from_row(row) for row in reversed(rows[:limit])),
        len(rows) > limit,
        identity[0] if identity is not None else current.username,
        has_newer=newer,
    )
