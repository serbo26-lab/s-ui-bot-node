"""Private per-panel subscription annotations. No note goes to the panel."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256

import aiosqlite

from sui_bot.interaction.models import Change, InputContext, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage.database import Database

NOTE = "subscription.note"


class Notes:
    def __init__(self, database: Database, panel: str) -> None:
        self.database, self.panel = database, panel
        self.scope = sha256(panel.encode()).hexdigest()

    async def read(self, owner: int, client: int) -> str:
        async with self.database.connect() as conn:
            rows = await conn.execute_fetchall(
                "SELECT note FROM subscription_notes WHERE panel=? AND owner=? AND client=?",
                (self.panel, owner, client),
            )
        return next((str(row[0]) for row in rows), "")

    async def begin(
        self, inputs: InputCoordinator, owner: int, client: int, message: int, update: int
    ) -> tuple[InputContext, str]:
        now = datetime.now(UTC)

        async def target(conn: aiosqlite.Connection) -> Target[str]:
            rows = await conn.execute_fetchall(
                "SELECT note FROM subscription_notes WHERE panel=? AND owner=? AND client=?",
                (self.panel, owner, client),
            )
            current = next((str(row[0]) for row in rows), "")
            return Target(
                f"{self.scope}:{client}:{message}", True, now + timedelta(minutes=10), current
            )

        return await inputs.begin(owner, NOTE, update, target, now=now)

    async def save(
        self, inputs: InputCoordinator, context: InputContext, update: int, client: int, text: str
    ) -> None:
        async def write(conn: aiosqlite.Connection, current: InputContext) -> Change[None]:
            key = (self.panel, current.actor_id, client)
            if text:
                await conn.execute(
                    "INSERT INTO subscription_notes(panel,owner,client,note) VALUES(?,?,?,?) "
                    "ON CONFLICT(panel,owner,client) DO UPDATE SET note=excluded.note",
                    (*key, text),
                )
            else:
                await conn.execute(
                    "DELETE FROM subscription_notes WHERE panel=? AND owner=? AND client=?", key
                )
            return Change(None, None)

        await inputs.change(context, update, write, now=datetime.now(UTC), require_input=True)
