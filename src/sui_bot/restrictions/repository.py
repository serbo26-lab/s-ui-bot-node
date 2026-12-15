"""Authorized revisioned block/unblock commands retain history without panel operations."""

import re
from collections.abc import Callable
from datetime import datetime

from sui_bot.identifiers import positive
from sui_bot.restrictions import store
from sui_bot.restrictions.models import Event, RestrictionConflict, RestrictionUnavailable, State
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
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
        positive(actor_id)
        positive(telegram_id)
        timestamp = to_timestamp(now)
        if not self.administrator(actor_id) or (blocked and self.administrator(telegram_id)):
            raise RestrictionUnavailable()
        if type(blocked) is not bool or not isinstance(reason, str):
            raise ValueError("A restriction needs an explicit target state and text reason")
        normalized = reason.strip()
        if len(normalized) > 2048 or (blocked and not normalized):
            raise ValueError("Blocking requires a reason of at most 2048 characters")
        if (
            type(expected_revision) is not int
            or expected_revision < 0
            or re.fullmatch(r"[0-9a-f]{32}", command_id) is None
        ):
            raise ValueError("Invalid restriction source revision or command identity")
        async with self.database.transaction() as connection:
            if await reference_for_actor(connection, telegram_id) is None:
                raise RestrictionUnavailable()
            saved = await store.receipt(connection, command_id)
            if saved is not None:
                if (saved.actor_id, saved.telegram_id, saved.blocked, saved.reason) != (
                    actor_id,
                    telegram_id,
                    blocked,
                    normalized,
                ):
                    raise RestrictionConflict()
                return saved
            previous = await store.last(connection, telegram_id)
            if (previous.revision if previous else 0) != expected_revision:
                raise RestrictionConflict()
            if bool(previous and previous.blocked) == blocked:
                raise RestrictionConflict()
            await connection.execute(
                "INSERT INTO customer_restrictions(command_id,telegram_id,actor_id,blocked,"
                "reason,created_at) VALUES(?,?,?,?,?,?)",
                (command_id, telegram_id, actor_id, blocked, normalized, timestamp),
            )
            result = await store.receipt(connection, command_id)
        if result is None:
            raise RestrictionUnavailable()
        return result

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
