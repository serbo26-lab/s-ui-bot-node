"""A pinned numeric recipient and a short-lived text form with a durable send receipt."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sui_bot.content.models import RichText

Phase = Literal["recipient", "choose", "body", "preview", "saved", "cancelled"]
Problem = Literal["query_invalid", "recipient_missing", "text_only", "empty_text", "text_too_long"]


class DirectMessageUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The direct message form is unavailable or changed")


@dataclass(frozen=True)
class Recipient:
    telegram_id: int = field(repr=False)
    username: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Form:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    revision: int
    phase: Phase
    query: str | None = field(repr=False)
    recipient: Recipient | None = field(repr=False)
    body: RichText = field(repr=False)
    expires_at: datetime
    saved_from_revision: int | None
    delivery_job: str | None = field(repr=False)

    @property
    def result_key(self) -> str | None:
        return self.delivery_job


@dataclass(frozen=True)
class Capture:
    form: Form | None = None
    problem: Problem | None = None

    @property
    def invalid(self) -> bool:
        return self.problem is not None
