"""Owner-bound forms share input ordering, saved receipts and concurrent-save recovery."""

from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import datetime
from typing import Protocol

import aiosqlite

from sui_bot.identifiers import positive
from sui_bot.interaction.models import Change, InputContext, InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage.timestamps import to_timestamp


class FormRecord(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def actor_id(self) -> int: ...

    @property
    def revision(self) -> int: ...

    @property
    def phase(self) -> str: ...

    @property
    def saved_from_revision(self) -> int | None: ...

    @property
    def result_key(self) -> str | None: ...


class FormSessions[F: FormRecord]:
    def __init__(
        self,
        inputs: InputCoordinator,
        feature: str,
        find: Callable[[aiosqlite.Connection, str, int, int], Awaitable[F]],
        unavailable: type[Exception],
        editable: frozenset[str],
    ) -> None:
        self.inputs, self.feature, self.find = inputs, feature, find
        self.unavailable, self.editable = unavailable, editable

    async def _find(self, form_id: str, actor_id: int, now: datetime) -> F:
        async with self.inputs.database.connect() as connection:
            return await self.find(connection, form_id, actor_id, to_timestamp(now))

    async def context(self, form_id: str, actor_id: int, now: datetime) -> InputContext:
        current = await self.inputs.current(actor_id, now=now)
        if current is None or current.feature != self.feature or current.reference != form_id:
            raise self.unavailable()
        return current

    async def get(self, form_id: str, actor_id: int, *, now: datetime) -> F:
        form = await self._find(form_id, actor_id, now)
        if form.phase != "saved":
            try:
                await self.context(form_id, actor_id, now)
            except self.unavailable:
                form = await self._find(form_id, actor_id, now)
                if form.phase != "saved":
                    raise
        return form

    async def change[T](
        self,
        form_id: str,
        actor_id: int,
        revision: int,
        update_id: int,
        operation: Callable[[aiosqlite.Connection, F], Awaitable[Change[T]]],
        now: datetime,
    ) -> T:
        current = await self.context(form_id, actor_id, now)

        async def apply(connection: aiosqlite.Connection, own: InputContext) -> Change[T]:
            form = await self.find(connection, own.reference, actor_id, to_timestamp(now))
            positive(revision)
            if form.revision != revision or form.phase not in self.editable:
                raise self.unavailable()
            return await operation(connection, form)

        return await self.inputs.change(current, update_id, apply, now=now)

    async def replay(self, form: F, revision: int, update_id: int, now: datetime) -> str:
        positive(revision)
        if form.phase != "saved" or form.saved_from_revision != revision or form.result_key is None:
            raise self.unavailable()
        with suppress(InputUnavailable):
            await self.inputs.record_update(form.actor_id, update_id, now=now)
        return form.result_key

    async def save(
        self,
        form_id: str,
        actor_id: int,
        revision: int,
        update_id: int,
        operation: Callable[[aiosqlite.Connection, F], Awaitable[str]],
        *,
        now: datetime,
    ) -> str:
        known = await self.get(form_id, actor_id, now=now)
        if known.phase == "saved":
            return await self.replay(known, revision, update_id, now)

        async def commit(connection: aiosqlite.Connection, form: F) -> Change[str]:
            return Change(await operation(connection, form), None)

        try:
            return await self.change(form_id, actor_id, revision, update_id, commit, now)
        except InputUnavailable, self.unavailable:
            latest = await self._find(form_id, actor_id, now)
            return await self.replay(latest, revision, update_id, now)

    async def cancel(
        self,
        form_id: str,
        actor_id: int,
        revision: int,
        update_id: int,
        operation: Callable[[aiosqlite.Connection, F], Awaitable[None]],
        *,
        now: datetime,
    ) -> None:
        known = await self.get(form_id, actor_id, now=now)
        if known.phase == "saved":
            with suppress(InputUnavailable):
                await self.inputs.record_update(actor_id, update_id, now=now)
            return

        async def discard(connection: aiosqlite.Connection, form: F) -> Change[None]:
            await operation(connection, form)
            return Change(None, None)

        await self.change(form_id, actor_id, revision, update_id, discard, now)
