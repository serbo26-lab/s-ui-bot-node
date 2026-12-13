"""Information reads are bounded snapshots; writes never call panel or Telegram APIs."""

from sui_bot.information import store
from sui_bot.information.models import Information, InformationUnavailable, LinkValue, Visibility
from sui_bot.storage.database import Database


class InformationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def get(self, *, public: bool = False) -> Information:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            current = await store.snapshot(connection)
        if public:
            if not current.visibility.enabled:
                raise InformationUnavailable()
            return Information(
                current.revision,
                current.visibility,
                tuple(item for item in current.links if item.value.enabled),
            )
        return current

    async def configure(self, value: Visibility, *, expected_revision: int) -> None:
        async with self.database.transaction() as connection:
            await store.configure(connection, value, expected_revision=expected_revision)

    async def add(self, value: LinkValue, *, expected_revision: int) -> str:
        async with self.database.transaction() as connection:
            return await store.add(connection, value, expected_revision=expected_revision)

    async def edit(self, identifier: str, value: LinkValue, *, expected_revision: int) -> None:
        async with self.database.transaction() as connection:
            await store.edit(connection, identifier, value, expected_revision=expected_revision)

    async def remove(self, identifier: str, *, expected_revision: int) -> None:
        async with self.database.transaction() as connection:
            await store.remove(connection, identifier, expected_revision=expected_revision)

    async def move(self, identifier: str, direction: int, *, expected_revision: int) -> None:
        async with self.database.transaction() as connection:
            await store.move(connection, identifier, direction, expected_revision=expected_revision)
