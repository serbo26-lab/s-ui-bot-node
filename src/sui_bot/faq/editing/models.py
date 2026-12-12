"""Text-editing state and saved receipts are separate from displayed navigation."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sui_bot.content.models import RichText


class EditKind(StrEnum):
    ROOT = "root"
    UPDATE = "update"
    CREATE_PAGE = "create_page"
    CREATE_LINK = "create_link"


class EditField(StrEnum):
    TITLE = "title"
    BODY = "body"
    URL = "url"


class EditPhase(StrEnum):
    INPUT = "input"
    PREVIEW = "preview"
    SAVED = "saved"
    CANCELLED = "cancelled"
    SUPERSEDED = "superseded"


class DraftUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("FAQ editing draft is unavailable or has changed")


@dataclass(frozen=True)
class EditDraft:
    id: str = field(repr=False)
    actor_id: int
    kind: EditKind
    target_id: int | None
    parent_id: int | None
    title: str = field(repr=False)
    body: RichText = field(repr=False)
    url: str | None = field(repr=False)
    enabled: bool
    base_revision: int
    revision: int
    phase: EditPhase
    input_field: EditField | None
    after_message_id: int
    origin_token: str | None = field(repr=False)
    expires_at: datetime
    result_id: int | None
    saved_from_revision: int | None


@dataclass(frozen=True)
class SaveReceipt:
    entry_id: int
    replayed: bool
