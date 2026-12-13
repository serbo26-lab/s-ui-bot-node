"""HTTPS-only connection settings and file-backed integration credentials."""

from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from sui_bot.integrations.panel.models import Reference


class PanelSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    api_url: str
    expected_panel_id: Reference
    token_file: Path
    timeout_seconds: float = Field(default=15, gt=0, le=60)

    @field_validator("api_url")
    @classmethod
    def integration_url(cls, value: str) -> str:
        try:
            url = httpx.URL(value)
        except httpx.InvalidURL:
            raise ValueError("Invalid panel integration URL") from None
        if (
            url.scheme != "https"
            or not url.host
            or url.username
            or url.password
            or url.query
            or url.fragment
            or not url.path.endswith("/apiv2/bot/v1/")
        ):
            raise ValueError("An HTTPS bot/v1 API root without credentials or query is required")
        return str(url)

    def token(self) -> SecretStr:
        value = self.token_file.read_text(encoding="utf-8").strip()
        if not value or any(ord(char) < 33 or ord(char) > 126 for char in value):
            raise ValueError("Invalid panel integration token file")
        return SecretStr(value)
