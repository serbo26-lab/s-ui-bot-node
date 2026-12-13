"""Versioned content reads and conditional writes; seeding never overwrites."""

from collections.abc import Mapping

from sui_bot.content import store
from sui_bot.content.codec import decode_text, encode_entities
from sui_bot.content.models import RichText
from sui_bot.content.store import ContentConflict as ContentConflict
from sui_bot.content.store import ContentSnapshot
from sui_bot.storage.database import Database


class ContentRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def seed(self, resources: Mapping[str, RichText]) -> None:
        async with self.database.transaction() as connection:
            await connection.executemany(
                "INSERT INTO content(key,text,entities_json) VALUES(?,?,?) "
                "ON CONFLICT(key) DO NOTHING",
                [
                    (
                        key,
                        value.text,
                        encode_entities(value),
                    )
                    for key, value in resources.items()
                ],
            )

    async def get(self, key: str) -> RichText:
        return (await self.snapshot(key)).value

    async def get_many(self, keys: tuple[str, ...]) -> tuple[RichText, ...]:
        if len(keys) > 128:
            raise ValueError("A content read batch is bounded to 128 keys")
        if not keys:
            return ()
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT key,text,entities_json FROM content WHERE deleted=0 AND key IN ("
                + ",".join("?" for _ in keys)
                + ")",
                keys,
            ) as cursor,
        ):
            found = {
                row["key"]: decode_text(row["text"], row["entities_json"])
                for row in await cursor.fetchall()
            }
        return tuple(found[key] for key in keys)

    async def snapshot(self, key: str) -> ContentSnapshot:
        async with self.database.connect() as connection:
            return await store.snapshot(connection, key)

    async def update(self, key: str, value: RichText, expected_revision: int) -> int:
        async with self.database.transaction() as connection:
            return await store.update(connection, key, value, expected_revision)

    async def delete(self, key: str, expected_revision: int) -> None:
        async with self.database.transaction() as connection:
            cursor = await connection.execute(
                "UPDATE content SET deleted=1,revision=revision+1 "
                "WHERE key=? AND revision=? AND deleted=0",
                (key, expected_revision),
            )
            if cursor.rowcount != 1:
                raise ContentConflict(key)
