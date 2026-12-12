"""Owner-checked ticket reads and immutable history decoding."""

import aiosqlite

from sui_bot.content.codec import decode_text
from sui_bot.identifiers import positive
from sui_bot.storage.timestamps import from_timestamp
from sui_bot.support.models import Actor, Ticket, TicketMessage, TicketUnavailable


def ticket_from_row(row: aiosqlite.Row) -> Ticket:
    return Ticket(
        row["id"],
        row["user_id"],
        row["username"],
        row["status"],
        row["waiting_for"],
        row["subject"],
        from_timestamp(row["created_at"]),
        from_timestamp(row["updated_at"]),
        from_timestamp(row["closed_at"]) if row["closed_at"] is not None else None,
        from_timestamp(row["last_user_reopen_at"])
        if row["last_user_reopen_at"] is not None
        else None,
        from_timestamp(row["last_admin_reply_at"])
        if row["last_admin_reply_at"] is not None
        else None,
        row["revision"],
    )


def message_from_row(row: aiosqlite.Row) -> TicketMessage:
    return TicketMessage(
        row["id"],
        row["ticket_id"],
        row["sender_user_id"],
        row["sender_role"],
        decode_text(row["message_text"], row["entities_json"]),
        bool(row["is_note"]),
        row["content_type"],
        row["file_id"],
        row["file_name"],
        row["mime_type"],
        from_timestamp(row["created_at"]),
        row["content_revision"],
    )


async def ticket(connection: aiosqlite.Connection, actor: Actor, ticket_id: int) -> Ticket:
    positive(ticket_id)
    async with connection.execute(
        "SELECT * FROM support_tickets WHERE id=?", (ticket_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None or (row["user_id"] != actor.user_id and not actor.administrator):
        raise TicketUnavailable()
    return ticket_from_row(row)


async def active_id(connection: aiosqlite.Connection, user_id: int) -> int | None:
    async with connection.execute(
        "SELECT id FROM support_tickets WHERE user_id=? AND status IN ('open','answered')",
        (user_id,),
    ) as cursor:
        row = await cursor.fetchone()
    return row[0] if row is not None else None
