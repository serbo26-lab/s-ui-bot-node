"""One editable trial policy; the global issuance flag remains shared with the menu."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

import aiosqlite

from sui_bot.features import store as features
from sui_bot.features.models import Feature, FeatureSnapshot
from sui_bot.identifiers import SQLITE_INTEGER_MAX
from sui_bot.trials import store
from sui_bot.trials.models import TrialSettings


class SettingsUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The trial settings form is unavailable")


class SettingsConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Trial settings changed; review their current values")


class SettingField(StrEnum):
    ENABLED = "enabled"
    DURATION = "duration_days"
    RETENTION = "retention_days"
    REPEAT = "repeat_enabled"
    COOLDOWN = "cooldown_days"

    @property
    def toggle(self) -> bool:
        return self in {self.ENABLED, self.REPEAT}


@dataclass(frozen=True)
class SettingsSnapshot:
    settings: TrialSettings
    policy: FeatureSnapshot

    def value(self, field: SettingField) -> int:
        if field == SettingField.ENABLED:
            return int(self.policy.enabled(Feature.TRIAL))
        return int(getattr(self.settings, field.value))


async def snapshot(connection: aiosqlite.Connection) -> SettingsSnapshot:
    return SettingsSnapshot(await store.settings(connection), await features.snapshot(connection))


def numeric_value(field: SettingField, text: str | None, now: datetime) -> int:
    value = text.strip() if text is not None else ""
    if field.toggle or re.fullmatch(r"\d{1,19}", value, re.ASCII) is None:
        raise ValueError("An integer day count is required")
    number = int(value)
    # Use the same strict policy model; duration also needs a renderable UTC
    # expiry. This is a technical date boundary, not a commercial day limit.
    TrialSettings.model_validate({field.value: number})
    if field == SettingField.DURATION:
        latest = (datetime.max.replace(tzinfo=UTC) - now.astimezone(UTC)).days
        if number > latest:
            raise ValueError("The resulting expiry exceeds the supported UTC range")
    return number


async def configure(
    connection: aiosqlite.Connection,
    current: SettingsSnapshot,
    field: SettingField,
    value: int,
    now: datetime,
) -> None:
    if field.toggle and value not in {0, 1}:
        raise SettingsUnavailable()
    if field == SettingField.ENABLED:
        await features.configure(
            connection, Feature.TRIAL, bool(value), expected_revision=current.policy.revision
        )
        return
    if current.settings.revision == SQLITE_INTEGER_MAX:
        raise SettingsConflict()
    if not field.toggle:
        try:
            numeric_value(field, str(value), now)
        except ValueError:
            raise SettingsUnavailable() from None
    values = TrialSettings.model_validate(
        current.settings.model_dump() | {field.value: bool(value) if field.toggle else value}
    )
    await connection.execute(
        "UPDATE trial_settings SET duration_days=?,retention_days=?,repeat_enabled=?,"
        "cooldown_days=?,revision=revision+1 WHERE singleton=1",
        (values.duration_days, values.retention_days, values.repeat_enabled, values.cooldown_days),
    )
