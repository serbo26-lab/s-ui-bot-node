"""Transaction-local album intake; later parts enrich only their bound message."""

from datetime import datetime

import aiosqlite

from sui_bot.content.codec import encode_entities
from sui_bot.content.media import Attachment
from sui_bot.content.models import RichText
from sui_bot.support import posting, receipts, sources
from sui_bot.support.album_models import AlbumSource, AlbumTarget, NewTicket
from sui_bot.support.media import decode_album, group_snapshot
from sui_bot.support.models import Actor, Payload, Receipt, TicketConflict, TicketUnavailable
from sui_bot.support.queries import message_from_row, ticket


async def bound(
    connection: aiosqlite.Connection, actor: Actor, source: AlbumSource
) -> aiosqlite.Row | None:
    async with connection.execute(
        "SELECT g.*,m.sender_role FROM support_media_groups g JOIN support_messages m "
        "ON m.id=g.message_id WHERE g.actor_id=? AND g.chat_id=? AND g.group_id=?",
        source.group_key(actor),
    ) as cursor:
        row = await cursor.fetchone()
    if row is not None:
        await ticket(connection, actor, row["ticket_id"])
        if row["sender_role"] == "admin" and not actor.administrator:
            raise TicketUnavailable()
    return row


async def begin(
    connection: aiosqlite.Connection,
    actor: Actor,
    source: AlbumSource,
    attachment: Attachment,
    target: AlbumTarget,
    now: datetime,
) -> Receipt:
    source.authorize(actor)
    payload = group_snapshot((attachment,))
    fingerprint = receipts.request_hash(
        "album_create" if isinstance(target, NewTicket) else "album_reply",
        actor,
        target.subject if isinstance(target, NewTicket) else target.ticket_id,
        payload,
    )
    previous = await bound(connection, actor, source)
    if previous is not None:
        if (
            previous["start_hash"] != fingerprint
            or previous["first_source_id"] != source.message_id
        ):
            raise TicketConflict()
        return Receipt(previous["ticket_id"], previous["message_id"], True)
    if isinstance(target, NewTicket):
        receipt = await posting.create(
            connection, actor, target.subject, payload, source.key, target.username, now
        )
    else:
        receipt = await posting.reply(
            connection, actor, target.ticket_id, payload, source.key, False, now
        )
    if receipt.replayed:
        raise TicketConflict()
    await connection.execute(
        "INSERT INTO support_media_groups(actor_id,chat_id,group_id,ticket_id,message_id,"
        "first_source_id,start_hash) VALUES(?,?,?,?,?,?,?)",
        (
            *source.group_key(actor),
            receipt.ticket_id,
            receipt.message_id,
            source.message_id,
            fingerprint,
        ),
    )
    await store_part(connection, actor, source, payload, revision=1)
    await refresh(connection, receipt.message_id, 1)
    return receipt


async def append(
    connection: aiosqlite.Connection,
    actor: Actor,
    source: AlbumSource,
    attachment: Attachment,
) -> Receipt | None:
    group = await bound(connection, actor, source)
    if group is None:
        return None
    payload = group_snapshot((attachment,))
    async with connection.execute(
        "SELECT group_id,content_json FROM support_media_parts "
        "WHERE actor_id=? AND chat_id=? AND source_message_id=?",
        (actor.user_id, source.chat_id, source.message_id),
    ) as cursor:
        previous = await cursor.fetchone()
    if previous is not None:
        if previous["group_id"] != source.group_id or previous["content_json"] != payload.file_id:
            raise TicketConflict()
        return Receipt(group["ticket_id"], group["message_id"], True)
    fingerprint = receipts.request_hash("album_part", actor, group["message_id"], payload)
    if await receipts.replay(connection, actor, source.key, fingerprint) is not None:
        raise TicketConflict()
    async with connection.execute(
        "SELECT source_message_id,content_json FROM support_media_parts "
        "WHERE actor_id=? AND chat_id=? AND group_id=? ORDER BY source_message_id",
        source.group_key(actor),
    ) as cursor:
        rows = list(await cursor.fetchall())
    parts = [
        (row["source_message_id"], decode_album(row["content_json"], RichText(""))[0])
        for row in rows
    ]
    parts.append((source.message_id, attachment))
    combined = group_snapshot(tuple(item for _, item in sorted(parts, key=lambda item: item[0])))
    async with connection.execute(
        "SELECT * FROM support_messages WHERE id=?", (group["message_id"],)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise TicketUnavailable()
    revision = message_from_row(row).content_revision + 1
    await store_part(connection, actor, source, payload, revision=revision)
    await connection.execute(
        "UPDATE support_messages SET message_text=?,entities_json=?,file_id=?,content_revision=? "
        "WHERE id=?",
        (combined.body.text, encode_entities(combined.body), combined.file_id, revision, row["id"]),
    )
    await connection.execute(
        "UPDATE support_tickets SET revision=revision+1 WHERE id=?", (group["ticket_id"],)
    )
    await sources.album_part(
        connection, actor.user_id, source.message_id, group["message_id"], revision
    )
    await refresh(connection, group["message_id"], revision)
    return await receipts.save(
        connection, actor, source.key, fingerprint, group["ticket_id"], group["message_id"]
    )


async def store_part(
    connection: aiosqlite.Connection,
    actor: Actor,
    source: AlbumSource,
    payload: Payload,
    *,
    revision: int,
) -> None:
    await connection.execute(
        "INSERT INTO support_media_parts(actor_id,chat_id,group_id,source_message_id,"
        "content_json,accepted_revision) VALUES(?,?,?,?,?,?)",
        (*source.group_key(actor), source.message_id, payload.file_id, revision),
    )


async def refresh(connection: aiosqlite.Connection, message_id: int, revision: int) -> None:
    await connection.execute(
        "INSERT INTO support_history_refreshes(message_id,content_revision) VALUES(?,?) "
        "ON CONFLICT(message_id) DO UPDATE SET content_revision=excluded.content_revision",
        (message_id, revision),
    )
