"""Recheck intake in the transaction that creates a new commercial commitment."""

from contextvars import ContextVar

import aiosqlite

from sui_bot.restrictions import store
from sui_bot.restrictions.repository import Restrictions

# Only the authenticated actor in this update can have a promoted administrator's
# exemption. Backend commands with no such actor enforce the stored restriction.
incoming: ContextVar[tuple[Restrictions, int] | None] = ContextVar("incoming", default=None)


class CustomerBlocked(RuntimeError):
    def __init__(self) -> None:
        super().__init__("New customer actions are restricted")


async def _predates_restrictions(connection: aiosqlite.Connection) -> bool:
    # Offline migration rehearsals populate predecessors before upgrading.
    # A missing table in a current or incomplete schema must never allow a write.
    from sui_bot.storage.migrations import MIGRATIONS

    async with connection.execute(
        "SELECT version,checksum FROM schema_migrations ORDER BY version"
    ) as cursor:
        history = [tuple(row) for row in await cursor.fetchall()]
    return 0 < len(history) < 40 and history == [
        (step.version, step.checksum) for step in MIGRATIONS[: len(history)]
    ]


async def require_open(connection: aiosqlite.Connection, telegram_id: int) -> None:
    try:
        last = await store.last(connection, telegram_id)
    except aiosqlite.OperationalError as error:
        if (
            str(error) == "no such table: customer_restrictions"
            and incoming.get() is None
            and await _predates_restrictions(connection)
        ):
            return
        raise
    if last is None or not last.blocked:
        return
    context = incoming.get()
    if context and context[1] == telegram_id and context[0].administrator(telegram_id):
        return
    raise CustomerBlocked()
