"""Transactional support use cases; no Telegram or network access inside them."""

from datetime import datetime

from sui_bot.identifiers import positive
from sui_bot.storage.database import Database
from sui_bot.support import directory, display, lifecycle, posting
from sui_bot.support.directory_models import TicketFilter, TicketPage, TicketPosition
from sui_bot.support.models import (
    Actor,
    Displayed,
    Payload,
    Receipt,
    Ticket,
    TicketMessage,
)
from sui_bot.support.queries import message_from_row, ticket


class SupportRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def get(self, actor: Actor, ticket_id: int) -> Ticket:
        async with self.database.connect() as connection:
            return await ticket(connection, actor, ticket_id)

    async def directory(
        self,
        actor: Actor,
        *,
        selected: TicketFilter = TicketFilter.ALL,
        query: str | None = None,
        after: TicketPosition | None = None,
        limit: int = 10,
    ) -> TicketPage:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            return await directory.page(
                connection, actor, selected=selected, query=query, after=after, limit=limit
            )

    async def unseen(self, actor: Actor, ticket_id: int) -> int:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            return await display.unseen(connection, actor, ticket_id)

    async def record_displayed(
        self,
        actor: Actor,
        ticket_id: int,
        messages: tuple[Displayed, ...],
        *,
        now: datetime,
    ) -> int:
        async with self.database.transaction() as connection:
            return await display.record(connection, actor, ticket_id, messages, now)

    async def create(
        self,
        actor: Actor,
        subject: str,
        payload: Payload,
        *,
        source_key: str,
        username: str | None = None,
        now: datetime,
    ) -> Receipt:
        async with self.database.transaction() as connection:
            return await posting.create(
                connection, actor, subject, payload, source_key, username, now
            )

    async def reply(
        self,
        actor: Actor,
        ticket_id: int,
        payload: Payload,
        *,
        source_key: str,
        note: bool = False,
        now: datetime,
    ) -> Receipt:
        async with self.database.transaction() as connection:
            return await posting.reply(connection, actor, ticket_id, payload, source_key, note, now)

    async def close(
        self, actor: Actor, ticket_id: int, *, expected_revision: int, now: datetime
    ) -> Ticket:
        async with self.database.transaction() as connection:
            return await lifecycle.close(connection, actor, ticket_id, expected_revision, now)

    async def reopen(
        self, actor: Actor, ticket_id: int, *, expected_revision: int, now: datetime
    ) -> Ticket:
        async with self.database.transaction() as connection:
            return await lifecycle.reopen(connection, actor, ticket_id, expected_revision, now)

    async def auto_close(self, *, now: datetime, limit: int = 128) -> tuple[int, ...]:
        async with self.database.transaction() as connection:
            return await lifecycle.auto_close(connection, now, limit)

    async def history(
        self, actor: Actor, ticket_id: int, *, before: int | None = None, limit: int = 12
    ) -> tuple[TicketMessage, ...]:
        if type(limit) is not int or not 1 <= limit <= 12:
            raise ValueError("Support history page must be between 1 and 12")
        if before is not None:
            positive(before)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            await ticket(connection, actor, ticket_id)
            where = "ticket_id=?" + ("" if actor.administrator else " AND is_note=0")
            args = (ticket_id,) if before is None else (ticket_id, before)
            if before is not None:
                where += " AND id<?"
            async with connection.execute(
                "SELECT * FROM support_messages WHERE " + where + " ORDER BY id DESC LIMIT ?",
                (*args, limit),
            ) as cursor:
                rows = list(await cursor.fetchall())
        return tuple(message_from_row(row) for row in reversed(rows))
