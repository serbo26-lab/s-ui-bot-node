"""Support form state; saved input remains separate from ticket lifecycle state."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sui_bot.support.models import Receipt


class FormKind(StrEnum):
    CREATE = "create"
    REPLY = "reply"
    NOTE = "note"


class FormPhase(StrEnum):
    TOPIC = "topic"
    MESSAGE = "message"
    SAVED = "saved"
    CANCELLED = "cancelled"


class FormUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Support input form is unavailable")


@dataclass(frozen=True)
class Form:
    id: str = field(repr=False)
    actor_id: int
    kind: FormKind
    phase: FormPhase
    requires_admin: bool
    ticket_id: int | None
    subject: str | None = field(repr=False)
    username: str | None = field(repr=False)
    origin_token: str = field(repr=False)
    after_message_id: int
    result_message_id: int | None
    submitted_message_id: int | None
    created_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class Capture:
    form: Form
    receipt: Receipt | None = None
    invalid: bool = False
    rejection: str | None = None
    retry_at: datetime | None = None
