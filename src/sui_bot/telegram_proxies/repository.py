"""URL metadata operations have no Telegram, panel, DNS or server side effects."""

from datetime import datetime

from sui_bot.storage.database import Database
from sui_bot.telegram_proxies import store
from sui_bot.telegram_proxies.models import Catalog, Settings, Value


class ProxyCatalog:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def read(self) -> Catalog:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            return await store.snapshot(connection)

    async def configure(self, value: Settings, *, revision: int) -> None:
        async with self.database.transaction() as connection:
            await store.configure(connection, value, revision)

    async def add(self, value: Value, *, revision: int, now: datetime) -> int:
        async with self.database.transaction() as connection:
            return await store.add(connection, value, revision, now)

    async def edit(self, identifier: int, value: Value, *, revision: int, now: datetime) -> None:
        async with self.database.transaction() as connection:
            await store.edit(connection, identifier, value, revision, now)

    async def remove(self, identifier: int, *, revision: int) -> None:
        async with self.database.transaction() as connection:
            await store.remove(connection, identifier, revision)

    async def move(self, identifier: int, direction: int, *, revision: int) -> None:
        async with self.database.transaction() as connection:
            await store.move(connection, identifier, direction, revision)
