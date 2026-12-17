"""Explicit, persistent route bindings; no title heuristics or automatic rebinding."""

from dataclasses import dataclass

from sui_bot.faq.instructions import KEYS
from sui_bot.faq.models import Entry, FaqUnavailable
from sui_bot.faq.queries import changing, get_entry
from sui_bot.faq.validation import validate_route
from sui_bot.storage.database import Database


@dataclass(frozen=True)
class RouteBinding:
    key: str
    entry_id: int | None


class FaqRoutes:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def register(self, keys: tuple[str, ...]) -> None:
        for key in keys:
            validate_route(key)
        async with self.database.transaction() as connection:
            cursor = await connection.executemany(
                "INSERT INTO faq_routes(route_key) VALUES(?) ON CONFLICT DO NOTHING",
                ((key,) for key in keys),
            )
            if cursor.rowcount > 0:
                await connection.execute(
                    "UPDATE faq_meta SET revision=revision+1 WHERE singleton=1"
                )

    async def list(self) -> tuple[RouteBinding, ...]:
        async with (
            self.database.connect() as connection,
            connection.execute("SELECT route_key,entry_id FROM faq_routes ORDER BY route_key") as c,
        ):
            return tuple(RouteBinding(row[0], row[1]) for row in await c.fetchall())

    async def bind(self, key: str, entry_id: int | None, *, expected_revision: int) -> None:
        validate_route(key)
        async with changing(self.database, expected_revision) as connection:
            if entry_id is not None:
                entry = await get_entry(connection, entry_id, hidden=True)
                if entry.url is not None:
                    raise ValueError("FAQ routes cannot target URL buttons")
            if key in KEYS:
                await connection.execute(
                    "INSERT INTO faq_routes(route_key) VALUES(?) ON CONFLICT DO NOTHING", (key,)
                )
            cursor = await connection.execute(
                "UPDATE faq_routes SET entry_id=? WHERE route_key=?", (entry_id, key)
            )
            if cursor.rowcount != 1:
                raise ValueError("FAQ route must be explicitly registered by its feature")

    async def resolve(self, key: str) -> Entry | None:
        validate_route(key)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            async with connection.execute(
                "SELECT entry_id FROM faq_routes WHERE route_key=?", (key,)
            ) as cursor:
                row = await cursor.fetchone()
            if row is None or row[0] is None:
                return None
            try:
                return await get_entry(connection, row[0])
            except FaqUnavailable:
                return None
