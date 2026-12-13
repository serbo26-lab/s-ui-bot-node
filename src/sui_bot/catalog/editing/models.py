"""Persisted one-shot metadata edits contain no Telegram-specific presentation."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sui_bot.content.models import RichText


class EditField(StrEnum):
    NEW = "new"
    TITLE = "title"
    DESCRIPTION = "description"


class EditPhase(StrEnum):
    INPUT = "input"
    PREVIEW = "preview"
    SAVED = "saved"
    CANCELLED = "cancelled"


class EditUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Catalog input is unavailable or changed")


@dataclass(frozen=True)
class EditForm:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    selected: EditField
    offer_key: str | None
    base_revision: int | None
    revision: int
    phase: EditPhase
    value: RichText = field(repr=False)
    expires_at: datetime
    result_key: str | None
    saved_from_revision: int | None


@dataclass(frozen=True)
class Capture:
    form: EditForm | None
    invalid: bool = False
