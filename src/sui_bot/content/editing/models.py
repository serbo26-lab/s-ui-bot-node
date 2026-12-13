"""Durable text previews retain native formatting and their original content revision."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sui_bot.content.models import RichText


class TextEditUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The editable text or its input is unavailable")


@dataclass(frozen=True)
class TextForm:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    content_key: str
    base_revision: int
    revision: int
    phase: Literal["input", "preview", "saved", "cancelled"]
    value: RichText = field(repr=False)
    expires_at: datetime
    saved_from_revision: int | None

    @property
    def result_key(self) -> str | None:
        return self.content_key if self.phase == "saved" else None


@dataclass(frozen=True)
class TextCapture:
    form: TextForm | None
    invalid: bool = False
