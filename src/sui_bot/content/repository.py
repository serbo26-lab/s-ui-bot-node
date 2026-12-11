"""Versioned content reads and conditional writes; seeding never overwrites."""

import json
from collections.abc import Mapping

from sui_bot.content.models import Entity, RichText
from sui_bot.storage.database import Database


class ContentConflict(RuntimeError):
    """An editor attempted to overwrite a newer content revision."""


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
                        json.dumps([e.to_dict() for e in value.entities], ensure_ascii=False),
                    )
                    for key, value in resources.items()
                ],
            )

    async def get(self, key: str) -> RichText:
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT text,entities_json FROM content WHERE key=? AND deleted=0", (key,)
            ) as cursor,
        ):
            row = await cursor.fetchone()
        if row is None:
            raise KeyError(key)
        return RichText(
            row["text"], tuple(Entity.from_dict(e) for e in json.loads(row["entities_json"]))
        )

    async def update(self, key: str, value: RichText, expected_revision: int) -> int:
        async with self.database.transaction() as connection:
            cursor = await connection.execute(
                "UPDATE content SET text=?,entities_json=?,revision=revision+1 "
                "WHERE key=? AND revision=? AND deleted=0",
                (
                    value.text,
                    json.dumps([e.to_dict() for e in value.entities], ensure_ascii=False),
                    key,
                    expected_revision,
                ),
            )
            if cursor.rowcount != 1:
                raise ContentConflict(key)
        return expected_revision + 1

    async def delete(self, key: str, expected_revision: int) -> None:
        async with self.database.transaction() as connection:
            cursor = await connection.execute(
                "UPDATE content SET deleted=1,revision=revision+1 "
                "WHERE key=? AND revision=? AND deleted=0",
                (key, expected_revision),
            )
            if cursor.rowcount != 1:
                raise ContentConflict(key)
