"""Pending policy decisions and immutable save receipts live only in bot storage."""

import re
from dataclasses import dataclass, field
from datetime import datetime

import aiosqlite

from sui_bot.interaction.models import InputContext
from sui_bot.reminders.fields import Selection, decode_policy
from sui_bot.reminders.models import Policy
from sui_bot.reminders.settings import SettingsUnavailable
from sui_bot.storage.timestamps import from_timestamp

FEATURE = "reminders.policy"

SCHEMA = (
    """CREATE TABLE reminder_policy_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        selection_json TEXT NOT NULL CHECK(json_valid(selection_json)),
        base_revision INTEGER NOT NULL CHECK(base_revision>0),
        before_json TEXT NOT NULL CHECK(json_valid(before_json)),
        draft_json TEXT CHECK(draft_json IS NULL OR json_valid(draft_json)),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL CHECK(phase IN ('input','preview','saved','cancelled')),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        CHECK(phase NOT IN ('preview','saved') OR draft_json IS NOT NULL),
        CHECK((phase='saved' AND saved_from_revision>0 AND saved_from_revision IS NOT NULL)
              OR (phase<>'saved' AND saved_from_revision IS NULL))
    ) STRICT""",
)


@dataclass(frozen=True)
class PolicyForm:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    selection: Selection
    base_revision: int
    before: Policy
    draft: Policy | None
    revision: int
    phase: str
    expires_at: datetime
    saved_from_revision: int | None

    @property
    def result_key(self) -> str | None:
        return self.selection.encode() if self.phase == "saved" else None


@dataclass(frozen=True)
class Capture:
    form: PolicyForm | None
    invalid: bool = False


async def find(
    connection: aiosqlite.Connection, identifier: str, actor: int, timestamp: int
) -> PolicyForm:
    if re.fullmatch(r"[0-9a-f]{32}", identifier) is None:
        raise SettingsUnavailable()
    async with connection.execute(
        "SELECT * FROM reminder_policy_forms WHERE id=? AND actor_id=? AND "
        "(phase='saved' OR (phase IN ('input','preview') AND expires_at>?))",
        (identifier, actor, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise SettingsUnavailable()
    try:
        return PolicyForm(
            row["id"],
            row["actor_id"],
            row["origin_token"],
            Selection.decode(row["selection_json"]),
            row["base_revision"],
            decode_policy(row["before_json"]),
            decode_policy(row["draft_json"]) if row["draft_json"] is not None else None,
            row["revision"],
            row["phase"],
            from_timestamp(row["expires_at"]),
            row["saved_from_revision"],
        )
    except ValueError, TypeError, KeyError:
        raise SettingsUnavailable() from None


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await cancel_form(connection, context.reference, context.actor_id)


async def cancel_form(connection: aiosqlite.Connection, identifier: str, actor: int) -> None:
    await connection.execute(
        "UPDATE reminder_policy_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase IN ('input','preview')",
        (identifier, actor),
    )
