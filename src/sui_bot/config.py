"""Validated configuration; loading settings has no network side effects."""

import os
import tomllib
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from sui_bot.external_sources.trust import SourceTrust
from sui_bot.information.contacts import PublicContacts
from sui_bot.integrations.panel.native.settings import NativePanelSettings
from sui_bot.payments.runtime.settings import PaymentRuntimeSettings
from sui_bot.users.models import TelegramId

CONFIG_DIRECTORY = Path(os.environ.get("SUI_BOT_CONFIG_DIRECTORY", "/etc/s-ui-node-bot"))
DEFAULT_TIMEZONE = "Europe/Moscow"


class TelegramSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    token_file: Path
    expected_bot_id: TelegramId
    administrators: tuple[TelegramId, ...] = Field(min_length=1)
    test_users: tuple[TelegramId, ...] = Field(default=(), repr=False)

    def token(self) -> SecretStr:
        value = self.token_file.read_text(encoding="utf-8").strip()
        if not value or ":" not in value:
            raise ValueError("Invalid Telegram token file")
        identifier, _, secret = value.partition(":")
        if (
            not identifier.isdecimal()
            or int(identifier) != self.expected_bot_id
            or len(secret) < 30
        ):
            raise ValueError("Telegram token does not match the configured bot identity")
        return SecretStr(value)

    def is_administrator(self, user_id: int) -> bool:
        return user_id in self.administrators

    def allows_customer(self, user_id: int) -> bool:
        return self.is_allowed_test_actor(user_id)

    def is_allowed_test_actor(self, user_id: int) -> bool:
        return self.is_administrator(user_id) or user_id in self.test_users


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    telegram: TelegramSettings
    database: Path
    content_file: Path
    timezone: str = DEFAULT_TIMEZONE
    panel: NativePanelSettings | None = None
    payments: PaymentRuntimeSettings | None = None
    source_trust: SourceTrust = Field(default_factory=SourceTrust)
    public_contacts: PublicContacts = Field(default_factory=PublicContacts)

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError:
            raise ValueError("Use an IANA timezone name") from None
        return value


def load_settings(path: Path) -> Settings:
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(CONFIG_DIRECTORY.resolve(strict=True)):
        raise ValueError("Configuration path is outside the configured directory")
    if resolved.suffix != ".toml" or not resolved.is_file():
        raise ValueError("Configuration must be a TOML file")
    with resolved.open("rb") as stream:
        return Settings.model_validate(tomllib.load(stream))
