"""Owner/message-bound navigation with restart-safe return context and expiry."""

import json
import secrets
from datetime import datetime, timedelta

import aiosqlite
from pydantic import ValidationError

from sui_bot.navigation.callbacks import parse_callback
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View, ViewState
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import from_timestamp, to_timestamp

MAX_STATE_BYTES = 8192
RESERVED_ACTIONS = {"back", "close"}


def _owner(actor_id: int, chat_id: int, administrator: bool) -> None:
    if (
        type(actor_id) is not int
        or not 0 < actor_id <= 9_223_372_036_854_775_807
        or type(chat_id) is not int
        or chat_id != actor_id
        or type(administrator) is not bool
    ):
        raise NavigationUnavailable()


def _message(message_id: int) -> None:
    if type(message_id) is not int or not 0 < message_id <= 9_223_372_036_854_775_807:
        raise NavigationUnavailable()


class NavigationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def origin(
        self,
        token: str,
        actor_id: int,
        chat_id: int,
        *,
        now: datetime,
        administrator: bool = False,
    ) -> View:
        """Load historical return context, never authorize an action on that context."""
        _owner(actor_id, chat_id, administrator)
        async with self.database.connect() as connection:
            return await self._find(
                connection, token, actor_id, chat_id, to_timestamp(now), administrator
            )

    async def create(
        self,
        actor_id: int,
        chat_id: int,
        state: ViewState,
        *,
        now: datetime,
        parent_token: str | None = None,
        requires_admin: bool = False,
        administrator: bool = False,
        lifetime: timedelta = timedelta(days=7),
    ) -> View:
        _owner(actor_id, chat_id, administrator)
        if type(requires_admin) is not bool:
            raise ValueError("An explicit boolean navigation role is required")
        if requires_admin and not administrator:
            raise NavigationUnavailable()
        if not timedelta(seconds=1) <= lifetime <= timedelta(days=30):
            raise ValueError("Navigation lifetime must be between one second and thirty days")
        if RESERVED_ACTIONS.intersection(state.actions):
            raise ValueError("Back and close are reserved navigation actions")
        payload = json.dumps(state.model_dump(), ensure_ascii=False, allow_nan=False)
        if len(payload.encode("utf-8")) > MAX_STATE_BYTES:
            raise ValueError("Navigation state exceeds its storage limit")
        created = to_timestamp(now)
        expires = to_timestamp(now + lifetime)
        token = secrets.token_urlsafe(18)
        async with self.database.transaction() as connection:
            if parent_token is not None:
                # Read under the same transaction so closing/expiry cannot race insertion.
                await self._find(
                    connection, parent_token, actor_id, chat_id, created, administrator
                )
            await connection.execute(
                "INSERT INTO navigation_views(token,actor_id,chat_id,state_json,parent_token,"
                "requires_admin,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?)",
                (token, actor_id, chat_id, payload, parent_token, requires_admin, created, expires),
            )
        # Return the serialized snapshot, never the caller's mutable dictionaries.
        return View(
            token,
            actor_id,
            chat_id,
            None,
            ViewState.model_validate_json(payload),
            parent_token,
            requires_admin,
            from_timestamp(created),
            from_timestamp(expires),
        )

    async def current(
        self, actor_id: int, message_id: int, *, now: datetime, administrator: bool = False
    ) -> View:
        """Read the current owner-bound card for contextual input, never another message."""
        _owner(actor_id, actor_id, administrator)
        _message(message_id)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            async with connection.execute(
                "SELECT active_token FROM navigation_messages "
                "WHERE actor_id=? AND chat_id=? AND message_id=?",
                (actor_id, actor_id, message_id),
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                raise NavigationUnavailable()
            return await self._find(
                connection, row[0], actor_id, actor_id, to_timestamp(now), administrator
            )

    async def bind(
        self,
        token: str,
        actor_id: int,
        chat_id: int,
        message_id: int,
        *,
        now: datetime,
        administrator: bool = False,
    ) -> None:
        async with self.database.transaction() as connection:
            await bind_context(connection, token, actor_id, chat_id, message_id, now, administrator)

    async def remember_return(
        self, prepared: View, source: View, *, now: datetime, administrator: bool = False
    ) -> View:
        """Retain a return target on a known message without changing its active controls."""
        if (
            prepared.actor_id != source.actor_id
            or prepared.chat_id != source.chat_id
            or prepared.requires_admin != source.requires_admin
            or prepared.message_id is not None
        ):
            raise NavigationUnavailable()
        async with self.database.transaction() as connection:
            current = await self._find(
                connection,
                source.token,
                source.actor_id,
                source.chat_id,
                to_timestamp(now),
                administrator,
            )
            if not await self._is_current(connection, current):
                raise NavigationUnavailable()
            cursor = await connection.execute(
                "UPDATE navigation_views SET message_id=? WHERE token=? "
                "AND actor_id=? AND chat_id=? AND requires_admin=? "
                "AND message_id IS NULL AND closed_at IS NULL AND expires_at>?",
                (
                    current.message_id,
                    prepared.token,
                    current.actor_id,
                    current.chat_id,
                    current.requires_admin,
                    to_timestamp(now),
                ),
            )
            if cursor.rowcount != 1:
                raise NavigationUnavailable()
            return await self._find(
                connection,
                prepared.token,
                current.actor_id,
                current.chat_id,
                to_timestamp(now),
                administrator,
            )

    async def resolve(
        self,
        data: str,
        actor_id: int,
        chat_id: int,
        message_id: int,
        *,
        now: datetime,
        administrator: bool = False,
    ) -> ResolvedAction:
        _owner(actor_id, chat_id, administrator)
        _message(message_id)
        token, action = parse_callback(data)
        async with self.database.connect() as connection:
            view = await self._find(
                connection, token, actor_id, chat_id, to_timestamp(now), administrator
            )
            if view.message_id != message_id or not await self._is_current(connection, view):
                raise NavigationUnavailable()
        if action == "close" or (action == "back" and view.parent_token is not None):
            return ResolvedAction(view, action, {})
        if action not in view.state.actions:
            raise NavigationUnavailable()
        return ResolvedAction(view, action, view.state.actions[action])

    async def parent(
        self,
        data: str,
        actor_id: int,
        chat_id: int,
        message_id: int,
        *,
        now: datetime,
        administrator: bool = False,
    ) -> View:
        resolved = await self.resolve(
            data, actor_id, chat_id, message_id, now=now, administrator=administrator
        )
        if resolved.name != "back" or resolved.view.parent_token is None:
            raise NavigationUnavailable()
        token = resolved.view.parent_token
        async with self.database.connect() as connection:
            return await self._find(
                connection, token, actor_id, chat_id, to_timestamp(now), administrator
            )

    async def close(
        self,
        data: str,
        actor_id: int,
        chat_id: int,
        message_id: int,
        *,
        now: datetime,
        administrator: bool = False,
    ) -> None:
        resolved = await self.resolve(
            data, actor_id, chat_id, message_id, now=now, administrator=administrator
        )
        if resolved.name != "close":
            raise NavigationUnavailable()
        async with self.database.transaction() as connection:
            if not await self._is_current(connection, resolved.view):
                raise NavigationUnavailable()
            await retire_context(connection, resolved.view.token, now)

    async def purge(self, *, now: datetime, limit: int = 200) -> int:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Purge batch size must be an integer between 1 and 1000")
        async with self.database.transaction() as connection:
            cursor = await connection.execute(
                "DELETE FROM navigation_views WHERE token IN (SELECT token FROM navigation_views "
                "WHERE expires_at<=? ORDER BY expires_at LIMIT ?)",
                (to_timestamp(now), limit),
            )
            return cursor.rowcount

    @staticmethod
    async def _is_current(connection: aiosqlite.Connection, view: View) -> bool:
        async with connection.execute(
            "SELECT 1 FROM navigation_messages "
            "WHERE actor_id=? AND chat_id=? AND message_id=? AND active_token=?",
            (view.actor_id, view.chat_id, view.message_id, view.token),
        ) as cursor:
            return await cursor.fetchone() is not None

    @staticmethod
    async def _find(
        connection: aiosqlite.Connection,
        token: str,
        actor_id: int,
        chat_id: int,
        timestamp: int,
        administrator: bool,
    ) -> View:
        async with connection.execute(
            "SELECT * FROM navigation_views WHERE token=? AND actor_id=? AND chat_id=? "
            "AND closed_at IS NULL AND expires_at>? AND (requires_admin=0 OR ?=1)",
            (token, actor_id, chat_id, timestamp, administrator),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None or row["message_id"] is None:
            raise NavigationUnavailable()
        try:
            state = ViewState.model_validate_json(row["state_json"])
        except ValidationError:
            raise NavigationUnavailable() from None
        return View(
            row["token"],
            row["actor_id"],
            row["chat_id"],
            row["message_id"],
            state,
            row["parent_token"],
            bool(row["requires_admin"]),
            from_timestamp(row["created_at"]),
            from_timestamp(row["expires_at"]),
        )


async def retire_context(connection: aiosqlite.Connection, token: str, now: datetime) -> None:
    """Retire an authorized context in the caller's transaction, retaining its history."""
    cursor = await connection.execute(
        "UPDATE navigation_views SET closed_at=? WHERE token=? AND closed_at IS NULL",
        (to_timestamp(now), token),
    )
    if cursor.rowcount != 1:
        raise NavigationUnavailable()
    await deactivate_context(connection, token)


async def deactivate_context(connection: aiosqlite.Connection, token: str) -> None:
    """Disable current callbacks while retaining an authorized historical return source."""
    await connection.execute("DELETE FROM navigation_messages WHERE active_token=?", (token,))


async def bind_context(
    connection: aiosqlite.Connection,
    token: str,
    actor_id: int,
    chat_id: int,
    message_id: int,
    now: datetime,
    administrator: bool,
    *,
    expected_token: str | None = None,
) -> None:
    """Bind once inside a caller-owned transaction, optionally replacing one exact source."""
    _owner(actor_id, chat_id, administrator)
    _message(message_id)
    if expected_token is not None:
        async with connection.execute(
            "SELECT active_token FROM navigation_messages "
            "WHERE actor_id=? AND chat_id=? AND message_id=?",
            (actor_id, chat_id, message_id),
        ) as cursor:
            current = await cursor.fetchone()
        if current is None or current[0] not in {expected_token, token}:
            raise NavigationUnavailable()
    cursor = await connection.execute(
        "UPDATE navigation_views SET message_id=? "
        "WHERE token=? AND actor_id=? AND chat_id=? "
        "AND closed_at IS NULL AND expires_at>? AND (requires_admin=0 OR ?=1) "
        "AND message_id IS NULL",
        (message_id, token, actor_id, chat_id, to_timestamp(now), administrator),
    )
    if cursor.rowcount == 1:
        await connection.execute(
            "INSERT INTO navigation_messages(actor_id,chat_id,message_id,active_token) "
            "VALUES(?,?,?,?) ON CONFLICT(actor_id,chat_id,message_id) "
            "DO UPDATE SET active_token=excluded.active_token",
            (actor_id, chat_id, message_id, token),
        )
    else:
        view = await NavigationRepository._find(
            connection, token, actor_id, chat_id, to_timestamp(now), administrator
        )
        if view.message_id != message_id or not await NavigationRepository._is_current(
            connection, view
        ):
            raise NavigationUnavailable()
