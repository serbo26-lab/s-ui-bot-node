"""Feature changes and input routing commit together under BEGIN IMMEDIATE."""

from collections.abc import Awaitable, Callable
from datetime import datetime
from uuid import uuid4

import aiosqlite

from sui_bot.interaction.models import Change, InputContext, InputUnavailable, Target
from sui_bot.interaction.store import (
    advance,
    feature_name,
    guard,
    identifier,
    load,
    validate_target,
)
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp

CancelHook = Callable[[aiosqlite.Connection, InputContext], Awaitable[None]]


class InputCoordinator:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.features: dict[str, CancelHook | None] = {}

    def register(self, feature: str, cancel: CancelHook | None = None) -> None:
        feature_name(feature)
        if feature in self.features:
            raise ValueError("An input feature must be registered once")
        self.features[feature] = cancel

    async def current(self, actor_id: int, *, now: datetime) -> InputContext | None:
        identifier(actor_id)
        async with self.database.connect() as connection:
            context = await load(connection, actor_id)
        if context is None or context.expires_at <= now or context.feature not in self.features:
            return None
        return context

    async def begin[T](
        self,
        actor_id: int,
        feature: str,
        update_id: int,
        build: Callable[[aiosqlite.Connection], Awaitable[Target[T]]],
        *,
        now: datetime,
    ) -> tuple[InputContext, T]:
        identifier(actor_id)
        identifier(update_id)
        if feature not in self.features:
            raise ValueError("An input feature must be registered before use")
        timestamp = to_timestamp(now)
        async with self.database.transaction() as connection:
            await guard(connection, actor_id, update_id, timestamp)
            await self._cancel(connection, actor_id)
            target = await build(connection)
            validate_target(target, timestamp)
            context = InputContext(
                uuid4().hex,
                actor_id,
                feature,
                target.reference,
                target.awaiting,
                update_id,
                now,
                target.expires_at,
            )
            await connection.execute(
                "INSERT INTO input_contexts(actor_id,id,feature,reference,awaiting,"
                "after_update_id,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?)",
                (
                    actor_id,
                    context.id,
                    feature,
                    target.reference,
                    target.awaiting,
                    update_id,
                    timestamp,
                    to_timestamp(target.expires_at),
                ),
            )
            await advance(connection, actor_id, update_id, timestamp)
            return context, target.value

    async def change[T](
        self,
        context: InputContext,
        update_id: int,
        operation: Callable[[aiosqlite.Connection, InputContext], Awaitable[Change[T]]],
        *,
        now: datetime,
        require_input: bool = False,
    ) -> T:
        identifier(update_id)
        timestamp = to_timestamp(now)
        async with self.database.transaction() as connection:
            await guard(connection, context.actor_id, update_id, timestamp)
            current = await load(connection, context.actor_id)
            if (
                current is None
                or current.id != context.id
                or current.expires_at <= now
                or current.feature not in self.features
                or update_id <= current.after_update_id
                or (require_input and not current.awaiting)
            ):
                raise InputUnavailable()
            change = await operation(connection, current)
            if change.awaiting is None:
                await connection.execute("DELETE FROM input_contexts WHERE id=?", (current.id,))
            elif type(change.awaiting) is bool:
                await connection.execute(
                    "UPDATE input_contexts SET awaiting=?,after_update_id=? WHERE id=?",
                    (change.awaiting, update_id, current.id),
                )
            else:
                raise ValueError("An input transition requires an explicit next phase")
            await advance(connection, context.actor_id, update_id, timestamp)
            return change.value

    async def finish(self, context: InputContext, update_id: int, *, now: datetime) -> None:
        async def discard(connection: aiosqlite.Connection, current: InputContext) -> Change[None]:
            hook = self.features.get(current.feature)
            if hook is not None:
                await hook(connection, current)
            return Change(None, None)

        await self.change(context, update_id, discard, now=now)

    async def cancel(self, actor_id: int, update_id: int, *, now: datetime) -> None:
        identifier(actor_id)
        identifier(update_id)
        timestamp = to_timestamp(now)
        async with self.database.transaction() as connection:
            await guard(connection, actor_id, update_id, timestamp)
            await self._cancel(connection, actor_id)
            await advance(connection, actor_id, update_id, timestamp)

    async def record_update(self, actor_id: int, update_id: int, *, now: datetime) -> None:
        """Record an accepted out-of-input action without ending a newer context."""
        identifier(actor_id)
        identifier(update_id)
        timestamp = to_timestamp(now)
        async with self.database.transaction() as connection:
            await guard(connection, actor_id, update_id, timestamp)
            await advance(connection, actor_id, update_id, timestamp)

    async def _cancel(self, connection: aiosqlite.Connection, actor_id: int) -> None:
        current = await load(connection, actor_id)
        if current is None:
            return
        hook = self.features.get(current.feature)
        if hook is not None:
            await hook(connection, current)
        await connection.execute("DELETE FROM input_contexts WHERE id=?", (current.id,))
