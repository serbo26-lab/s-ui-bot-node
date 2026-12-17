"""External metadata operations never fetch sources or modify panel clients."""

from datetime import datetime

from sui_bot.external_sources import check_store, store
from sui_bot.external_sources.models import (
    Catalog,
    Definition,
    Link,
    PreparedSource,
    Source,
    SourceInput,
    SourceUnavailable,
)
from sui_bot.storage.database import Database


class SourceCatalog:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def read(self) -> Catalog:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            return await store.snapshot(connection)

    async def get(self, identifier: int) -> Source:
        async with self.database.connect() as connection:
            return await store.find(connection, identifier)

    async def add(self, value: SourceInput, *, revision: int, now: datetime) -> int:
        async with self.database.transaction() as connection:
            return await store.add(connection, value, revision, now)

    async def add_prepared(self, prepared: PreparedSource, *, revision: int, now: datetime) -> int:
        async with self.database.transaction() as connection:
            identifier = await store.add(connection, prepared.value, revision, now)
            await check_store.checked(
                connection, identifier, prepared.value.links, 1, prepared.checked_at
            )
            return identifier

    async def replace_prepared(
        self, identifier: int, prepared: PreparedSource, *, revision: int, now: datetime
    ) -> None:
        async with self.database.transaction() as connection:
            previous = await store.find(connection, identifier)
            if previous.value is None:
                raise SourceUnavailable()
            value = Definition(
                **prepared.value.model_dump(),
                enabled=previous.value.enabled,
                assignment=previous.value.assignment,
            )
            await store.edit(connection, identifier, value, revision, now)
            await check_store.checked(
                connection, identifier, value.links, previous.revision + 1, prepared.checked_at
            )

    async def edit(
        self, identifier: int, value: Definition, *, revision: int, now: datetime
    ) -> None:
        async with self.database.transaction() as connection:
            await store.edit(connection, identifier, value, revision, now)

    async def remove(self, identifier: int, *, revision: int, now: datetime) -> None:
        async with self.database.transaction() as connection:
            await store.remove(connection, identifier, revision, now)

    async def checked(
        self,
        identifier: int,
        links: tuple[Link, ...] | None,
        *,
        revision: int,
        now: datetime,
    ) -> bool:
        async with self.database.transaction() as connection:
            return await check_store.checked(connection, identifier, links, revision, now)
