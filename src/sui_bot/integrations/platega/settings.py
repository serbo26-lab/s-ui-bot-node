"""File-backed credentials and a clean HTTPS provider root."""

from pathlib import Path
from uuid import UUID

from pydantic import Field, SecretStr, field_validator

from sui_bot.integrations.platega.models import Value, identifier
from sui_bot.integrations.urls import https_url


class Credentials(Value):
    merchant_id: UUID = Field(repr=False)
    secret: SecretStr

    _identity = field_validator("merchant_id", mode="before")(identifier)

    @field_validator("secret")
    @classmethod
    def valid_secret(cls, value: SecretStr) -> SecretStr:
        plain = value.get_secret_value()
        if not 1 <= len(plain) <= 1024 or any(not 33 <= ord(char) <= 126 for char in plain):
            raise ValueError("Invalid provider secret file")
        return value


class PlategaSettings(Value):
    api_url: str = "https://api.platega.io/"
    merchant_id_file: Path
    secret_file: Path
    timeout_seconds: float = Field(default=15, gt=0, le=60, allow_inf_nan=False)

    @field_validator("api_url")
    @classmethod
    def https_root(cls, value: str) -> str:
        url = https_url(value)
        if url.query or url.path != "/":
            raise ValueError("A clean HTTPS provider root is required")
        return str(url)

    def credentials(self) -> Credentials:
        merchant = identifier(self.merchant_id_file.read_text(encoding="utf-8").strip())
        secret = self.secret_file.read_text(encoding="utf-8").strip()
        return Credentials(merchant_id=merchant, secret=SecretStr(secret))
