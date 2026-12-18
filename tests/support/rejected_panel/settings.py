"""HTTPS-only connection settings and file-backed integration credentials."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from sui_bot.integrations.urls import https_url
from tests.support.rejected_panel.models import Reference


class PanelSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    api_url: str
    expected_panel_id: Reference
    token_file: Path
    timeout_seconds: float = Field(default=15, gt=0, le=60)

    @field_validator("api_url")
    @classmethod
    def integration_url(cls, value: str) -> str:
        url = https_url(value)
        if url.query or not url.path.endswith("/apiv2/bot/v1/"):
            raise ValueError("An HTTPS bot/v1 API root without credentials or query is required")
        return str(url)

    def token(self) -> SecretStr:
        value = self.token_file.read_text(encoding="utf-8").strip()
        if not value or any(ord(char) < 33 or ord(char) > 126 for char in value):
            raise ValueError("Invalid panel integration token file")
        return SecretStr(value)
