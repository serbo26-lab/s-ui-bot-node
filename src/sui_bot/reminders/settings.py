"""One bot-owned shared reminder policy; native access remains authoritative."""

import json
from dataclasses import dataclass

import aiosqlite

from sui_bot.identifiers import SQLITE_INTEGER_MAX
from sui_bot.reminders.models import Policy
from sui_bot.storage.database import Database

SCHEMA = (
    """CREATE TABLE reminder_settings (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        revision INTEGER NOT NULL CHECK(revision>0),
        paid_enabled INTEGER NOT NULL CHECK(paid_enabled IN (0,1)),
        trial_enabled INTEGER NOT NULL CHECK(trial_enabled IN (0,1)),
        intervals_json TEXT NOT NULL CHECK(json_valid(intervals_json)
            AND json_type(intervals_json)='array' AND json_array_length(intervals_json)=4),
        enabled_json TEXT NOT NULL CHECK(json_valid(enabled_json)
            AND json_type(enabled_json)='array' AND json_array_length(enabled_json)=4)
    ) STRICT""",
    "INSERT INTO reminder_settings VALUES(1,1,1,1,'[259200,172800,86400,43200]',"
    "'[true,true,true,true]')",
)


class SettingsUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The shared reminder policy is unavailable")


class SettingsConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The reminder policy changed; review its current values")


@dataclass(frozen=True)
class SettingsSnapshot:
    revision: int
    policy: Policy


async def snapshot(connection: aiosqlite.Connection) -> SettingsSnapshot:
    async with connection.execute("SELECT * FROM reminder_settings WHERE singleton=1") as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise SettingsUnavailable()
    try:
        policy = Policy(
            paid=bool(row["paid_enabled"]),
            trial=bool(row["trial_enabled"]),
            intervals=tuple(json.loads(row["intervals_json"])),
            enabled=tuple(json.loads(row["enabled_json"])),
        )
    except ValueError, TypeError:
        raise SettingsUnavailable() from None
    return SettingsSnapshot(row["revision"], policy)


async def configure(
    connection: aiosqlite.Connection, expected: SettingsSnapshot, policy: Policy
) -> None:
    if expected.revision == SQLITE_INTEGER_MAX:
        raise SettingsConflict()
    if await snapshot(connection) != expected:
        raise SettingsConflict()
    async with connection.execute(
        "UPDATE reminder_settings SET paid_enabled=?,trial_enabled=?,intervals_json=?,"
        "enabled_json=?,revision=revision+1 WHERE singleton=1 AND revision=?",
        (
            policy.paid,
            policy.trial,
            json.dumps(policy.intervals),
            json.dumps(policy.enabled),
            expected.revision,
        ),
    ) as cursor:
        if cursor.rowcount != 1:
            raise SettingsConflict()


class ReminderSettings:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def read(self) -> SettingsSnapshot:
        async with self.database.connect() as connection:
            return await snapshot(connection)
