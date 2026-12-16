"""Owner-bound reason forms are separate from immutable restriction events."""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

import aiosqlite

from sui_bot.interaction.models import InputContext
from sui_bot.restrictions.models import RestrictionUnavailable
from sui_bot.storage.timestamps import from_timestamp

FEATURE = "customer.restriction"

SCHEMA = (
    """CREATE TABLE customer_restriction_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        telegram_id INTEGER NOT NULL REFERENCES customers(telegram_id) ON DELETE RESTRICT,
        blocked INTEGER NOT NULL CHECK(blocked IN (0,1)),
        base_revision INTEGER NOT NULL CHECK(base_revision>=0),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL CHECK(phase IN ('input','preview','saved','cancelled')),
        reason TEXT NOT NULL DEFAULT '' CHECK(length(reason)<=2048),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        CHECK((phase='saved' AND saved_from_revision IS NOT NULL AND saved_from_revision>0)
              OR (phase<>'saved' AND saved_from_revision IS NULL))
    ) STRICT""",
)


@dataclass(frozen=True)
class Form:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    telegram_id: int = field(repr=False)
    blocked: bool
    base_revision: int
    revision: int
    phase: Literal["input", "preview", "saved", "cancelled"]
    reason: str = field(repr=False)
    expires_at: datetime
    saved_from_revision: int | None

    @property
    def result_key(self) -> str | None:
        return str(self.telegram_id) if self.phase == "saved" else None


@dataclass(frozen=True)
class Capture:
    form: Form | None
    invalid: bool = False


async def find(
    connection: aiosqlite.Connection, form_id: str, actor_id: int, timestamp: int
) -> Form:
    if re.fullmatch(r"[0-9a-f]{32}", form_id) is None:
        raise RestrictionUnavailable()
    async with connection.execute(
        "SELECT * FROM customer_restriction_forms WHERE id=? AND actor_id=? AND "
        "(phase='saved' OR (phase IN ('input','preview') AND expires_at>?))",
        (form_id, actor_id, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise RestrictionUnavailable()
    return Form(
        row["id"],
        row["actor_id"],
        row["origin_token"],
        row["telegram_id"],
        bool(row["blocked"]),
        row["base_revision"],
        row["revision"],
        row["phase"],
        row["reason"],
        from_timestamp(row["expires_at"]),
        row["saved_from_revision"],
    )


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await connection.execute(
        "UPDATE customer_restriction_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase IN ('input','preview')",
        (context.reference, context.actor_id),
    )
