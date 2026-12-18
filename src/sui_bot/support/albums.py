"""Durable album API, independent of Telegram polling and any current input form."""

from datetime import datetime

from sui_bot.content.media import Attachment
from sui_bot.storage.database import Database
from sui_bot.support import album_intake
from sui_bot.support.album_models import AlbumSource, AlbumTarget
from sui_bot.support.models import Actor, Displayed, Receipt, TicketUnavailable
from sui_bot.support.queries import ticket


class SupportAlbums:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def bound(self, actor: Actor, source: AlbumSource) -> bool:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            source.authorize(actor)
            blocked = await connection.execute_fetchall(
                "SELECT 1 FROM support_rejected_groups WHERE actor_id=? AND group_id=?",
                (actor.user_id, source.group_id),
            )
            # Route the remainder away from any new form. append() cannot bind
            # to a rejected group because it has no saved ticket message.
            return bool(blocked) or await album_intake.bound(connection, actor, source) is not None

    async def begin(
        self,
        actor: Actor,
        source: AlbumSource,
        attachment: Attachment,
        target: AlbumTarget,
        *,
        now: datetime,
    ) -> Receipt:
        async with self.database.transaction() as connection:
            return await album_intake.begin(connection, actor, source, attachment, target, now)

    async def append(
        self, actor: Actor, source: AlbumSource, attachment: Attachment
    ) -> Receipt | None:
        async with self.database.transaction() as connection:
            return await album_intake.append(connection, actor, source, attachment)

    async def source_ids(
        self, actor: Actor, ticket_id: int, displayed: Displayed
    ) -> tuple[int, ...]:
        """Only the sender's accepted source IDs within a particular rendered revision."""
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            await ticket(connection, actor, ticket_id)
            async with connection.execute(
                "SELECT g.* ,m.content_revision FROM support_media_groups g "
                "JOIN support_messages m ON m.id=g.message_id "
                "WHERE g.actor_id=? AND g.ticket_id=? AND g.message_id=?",
                (actor.user_id, ticket_id, displayed.message_id),
            ) as cursor:
                group = await cursor.fetchone()
            if group is None or displayed.content_revision > group["content_revision"]:
                raise TicketUnavailable()
            async with connection.execute(
                "SELECT source_message_id FROM support_media_parts "
                "WHERE actor_id=? AND chat_id=? AND group_id=? AND accepted_revision<=? "
                "ORDER BY source_message_id",
                (
                    actor.user_id,
                    group["chat_id"],
                    group["group_id"],
                    displayed.content_revision,
                ),
            ) as cursor:
                return tuple(row[0] for row in await cursor.fetchall())
