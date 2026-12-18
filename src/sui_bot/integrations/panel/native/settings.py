"""Existing native API root and backend-only file credential; no integration ID."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from sui_bot.integrations.panel.models import Reference
from sui_bot.integrations.urls import https_url


class NativePanelSettings(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, hide_input_in_errors=True, revalidate_instances="always"
    )

    # Local configuration name, not a native server identity.
    key: Reference = "primary"
    api_url: str
    token_file: Path
    timeout_seconds: float = Field(default=15, gt=0, le=60)
    conditional_client_writes: bool = False

    @field_validator("api_url")
    @classmethod
    def native_root(cls, value: str) -> str:
        url = https_url(value)
        path = url.path.rstrip("/")
        if url.query or not path.endswith("/apiv2") or "%" in url.path or "//" in url.path:
            raise ValueError("An HTTPS native apiv2 root without credentials or query is required")
        return str(url.copy_with(path=path + "/"))

    def token(self) -> SecretStr:
        value = self.token_file.read_text(encoding="utf-8").strip()
        if not value or any(ord(char) < 33 or ord(char) > 126 for char in value):
            raise ValueError("Invalid native panel token file")
        return SecretStr(value)
