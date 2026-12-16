"""Staged values and save receipts belong only to the bot database."""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

import aiosqlite

from sui_bot.features.models import PolicyRevision
from sui_bot.interaction.models import InputContext
from sui_bot.storage.timestamps import from_timestamp
from sui_bot.trials.settings import SettingField, SettingsUnavailable

FEATURE = "trial.settings"

SCHEMA = (
    """CREATE TABLE trial_settings_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        selected TEXT NOT NULL CHECK(selected IN
          ('enabled','duration_days','retention_days','repeat_enabled','cooldown_days')),
        base_revision INTEGER NOT NULL CHECK(base_revision>0),
        policy_json TEXT NOT NULL CHECK(json_valid(policy_json)),
        previous_value INTEGER NOT NULL CHECK(previous_value>=0),
        value INTEGER CHECK(value>=0),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL CHECK(phase IN ('input','preview','saved','cancelled')),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        CHECK(phase NOT IN ('preview','saved') OR value IS NOT NULL),
        CHECK((phase='saved' AND saved_from_revision IS NOT NULL AND saved_from_revision>0)
              OR (phase<>'saved' AND saved_from_revision IS NULL))
    ) STRICT""",
)


@dataclass(frozen=True)
class SettingsForm:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    selected: SettingField
    base_revision: int
    policy_revision: PolicyRevision
    previous_value: int
    value: int | None
    revision: int
    phase: Literal["input", "preview", "saved", "cancelled"]
    expires_at: datetime
    saved_from_revision: int | None

    @property
    def result_key(self) -> str | None:
        return self.selected.value if self.phase == "saved" else None


@dataclass(frozen=True)
class Capture:
    form: SettingsForm | None
    invalid: bool = False


async def find(
    connection: aiosqlite.Connection, form_id: str, actor_id: int, timestamp: int
) -> SettingsForm:
    if re.fullmatch(r"[0-9a-f]{32}", form_id) is None:
        raise SettingsUnavailable()
    async with connection.execute(
        "SELECT * FROM trial_settings_forms WHERE id=? AND actor_id=? AND "
        "(phase='saved' OR (phase IN ('input','preview') AND expires_at>?))",
        (form_id, actor_id, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise SettingsUnavailable()
    return SettingsForm(
        row["id"],
        row["actor_id"],
        row["origin_token"],
        SettingField(row["selected"]),
        row["base_revision"],
        PolicyRevision.model_validate_json(row["policy_json"]),
        row["previous_value"],
        row["value"],
        row["revision"],
        row["phase"],
        from_timestamp(row["expires_at"]),
        row["saved_from_revision"],
    )


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await connection.execute(
        "UPDATE trial_settings_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase IN ('input','preview')",
        (context.reference, context.actor_id),
    )
