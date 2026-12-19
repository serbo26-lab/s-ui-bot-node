"""Support values retain the legacy ticket/message field meanings."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sui_bot.content.models import RichText
from sui_bot.identifiers import positive

Status = Literal["open", "answered", "closed"]
WaitingFor = Literal["admin", "user", "closed"]
Role = Literal["user", "admin", "note", "system"]
ContentType = Literal["text", "photo", "document", "video", "audio", "voice", "album"]


class TicketUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Support ticket is unavailable")


class TicketConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Support ticket or source message changed")


class TicketRule(RuntimeError):
    def __init__(self, code: str, *, retry_at: datetime | None = None) -> None:
        super().__init__("Support lifecycle rule prevents this operation")
        self.code, self.retry_at = code, retry_at


@dataclass(frozen=True)
class Actor:
    user_id: int
    administrator: bool = False

    def __post_init__(self) -> None:
        positive(self.user_id)
        if type(self.administrator) is not bool:
            raise ValueError("An explicit support role is required")


@dataclass(frozen=True)
class Payload:
    body: RichText = field(repr=False)
    content_type: ContentType = "text"
    file_id: str | None = field(default=None, repr=False)
    file_name: str | None = field(default=None, repr=False)
    mime_type: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.content_type not in {
            "text",
            "photo",
            "document",
            "video",
            "audio",
            "voice",
            "album",
        }:
            raise ValueError("Unsupported support content type")
        if self.content_type == "text":
            if not self.body.text.strip() or self.file_id is not None:
                raise ValueError("A text support message requires text without an attachment")
        elif not self.file_id:
            raise ValueError("A support attachment requires its existing Telegram reference")


@dataclass(frozen=True)
class Ticket:
    id: int
    user_id: int
    username: str | None = field(repr=False)
    status: Status
    waiting_for: WaitingFor
    subject: str | None = field(repr=False)
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None
    last_user_reopen_at: datetime | None
    last_admin_reply_at: datetime | None
    revision: int


@dataclass(frozen=True)
class TicketMessage:
    id: int
    ticket_id: int
    sender_user_id: int
    sender_role: Role
    body: RichText = field(repr=False)
    is_note: bool
    content_type: str
    file_id: str | None = field(repr=False)
    file_name: str | None = field(repr=False)
    mime_type: str | None = field(repr=False)
    created_at: datetime
    content_revision: int


@dataclass(frozen=True)
class Displayed:
    message_id: int
    content_revision: int

    def __post_init__(self) -> None:
        positive(self.message_id)
        positive(self.content_revision)


@dataclass(frozen=True)
class Receipt:
    ticket_id: int
    message_id: int
    replayed: bool


@dataclass(frozen=True)
class TicketHistory:
    ticket: Ticket
    messages: tuple[TicketMessage, ...] = field(repr=False)
    has_older: bool
    current_username: str | None = field(repr=False)
    has_newer: bool = False
