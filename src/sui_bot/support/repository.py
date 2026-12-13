"""Transactional support use cases; no Telegram or network access inside them."""

from datetime import datetime

from sui_bot.storage.database import Database
from sui_bot.support import directory, display, history, lifecycle, posting
from sui_bot.support.directory_models import TicketFilter, TicketPage, TicketPosition
from sui_bot.support.models import (
    Actor,
    Displayed,
    Payload,
    Receipt,
    Ticket,
    TicketHistory,
    TicketMessage,
)
from sui_bot.support.queries import ticket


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
        owner_id: int | None = None,
    ) -> TicketPage:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            return await directory.page(
                connection,
                actor,
                selected=selected,
                query=query,
                after=after,
                limit=limit,
                owner_id=owner_id,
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
        return (await self.snapshot(actor, ticket_id, before=before, limit=limit)).messages

    async def snapshot(
        self, actor: Actor, ticket_id: int, *, before: int | None = None, limit: int = 12
    ) -> TicketHistory:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            return await history.page(connection, actor, ticket_id, before=before, limit=limit)
