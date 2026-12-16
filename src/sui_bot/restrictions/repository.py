"""Authorized revisioned block/unblock commands retain history without panel operations."""

from collections.abc import Callable
from datetime import datetime

import aiosqlite

from sui_bot.identifiers import positive
from sui_bot.restrictions import store
from sui_bot.restrictions.models import Command, Event, RestrictionUnavailable, State
from sui_bot.storage.database import Database
from sui_bot.users.store import reference_for_actor


class Restrictions:
    def __init__(self, database: Database, administrator: Callable[[int], bool]) -> None:
        self.database, self.administrator = database, administrator

    async def read(self, telegram_id: int) -> State:
        positive(telegram_id)
        async with self.database.connect() as connection:
            previous = await store.last(connection, telegram_id)
        protected = self.administrator(telegram_id)
        return State(bool(previous and previous.blocked and not protected), protected, previous)

    async def change(
        self,
        actor_id: int,
        telegram_id: int,
        blocked: bool,
        reason: str,
        *,
        expected_revision: int,
        command_id: str,
        now: datetime,
    ) -> Event:
        command = Command(
            actor_id=actor_id,
            telegram_id=telegram_id,
            blocked=blocked,
            reason=reason,
            expected_revision=expected_revision,
            command_id=command_id,
            now=now,
        )
        async with self.database.transaction() as connection:
            return await self.apply(connection, command)

    async def apply(self, connection: aiosqlite.Connection, command: Command) -> Event:
        if not self.administrator(command.actor_id) or (
            command.blocked and self.administrator(command.telegram_id)
        ):
            raise RestrictionUnavailable()
        if await reference_for_actor(connection, command.telegram_id) is None:
            raise RestrictionUnavailable()
        return await store.apply(connection, command)

    async def history(
        self, actor_id: int, telegram_id: int, *, before: int = 0
    ) -> tuple[Event, ...]:
        positive(actor_id)
        positive(telegram_id)
        if not self.administrator(actor_id):
            raise RestrictionUnavailable()
        if type(before) is not int or before < 0:
            raise ValueError("Invalid restriction history cursor")
        async with self.database.connect() as connection:
            return await store.history(connection, telegram_id, before, 16)
