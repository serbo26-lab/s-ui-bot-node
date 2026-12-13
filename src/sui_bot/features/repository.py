"""Feature policy shares information visibility and never modifies commercial state."""

from sui_bot.features import store
from sui_bot.features.models import Feature, FeatureSnapshot, PolicyRevision
from sui_bot.storage.database import Database


class FeatureRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def get(self) -> FeatureSnapshot:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            return await store.snapshot(connection)

    async def configure(
        self, feature: Feature, enabled: bool, *, expected_revision: PolicyRevision
    ) -> FeatureSnapshot:
        async with self.database.transaction() as connection:
            return await store.configure(
                connection, feature, enabled, expected_revision=expected_revision
            )
