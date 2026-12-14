"""File-backed credentials and a clean HTTPS provider root."""

from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from pydantic import Field, SecretStr, field_validator

from sui_bot.integrations.platega.models import Value, identifier


class Credentials(Value):
    merchant_id: UUID = Field(repr=False)
    secret: SecretStr


class PlategaSettings(Value):
    api_url: str = "https://api.platega.io/"
    merchant_id_file: Path
    secret_file: Path
    timeout_seconds: float = Field(default=15, gt=0, le=60, allow_inf_nan=False)

    @field_validator("api_url")
    @classmethod
    def https_root(cls, value: str) -> str:
        try:
            url = httpx.URL(value)
            parsed = urlsplit(value)
            _ = parsed.port  # Reject malformed authorities accepted by lenient HTTP parsers.
        except httpx.InvalidURL, ValueError:
            raise ValueError("A clean HTTPS provider root is required") from None
        if (
            url.scheme != "https"
            or not url.host
            or url.username
            or url.password
            or url.query
            or url.fragment
            or url.path != "/"
        ):
            raise ValueError("A clean HTTPS provider root is required")
        return str(url)

    def credentials(self) -> Credentials:
        merchant = identifier(self.merchant_id_file.read_text(encoding="utf-8").strip())
        secret = self.secret_file.read_text(encoding="utf-8").strip()
        if not 1 <= len(secret) <= 1024 or any(not 33 <= ord(char) <= 126 for char in secret):
            raise ValueError("Invalid provider secret file")
        return Credentials(merchant_id=merchant, secret=SecretStr(secret))
