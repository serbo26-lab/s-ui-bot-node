"""Draft metadata never exposes text, media references or recipients in repr."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sui_bot.broadcasts.audiences import Audience, AudienceSelection
from sui_bot.broadcasts.messages import BroadcastBody, UrlButton

Phase = Literal["body", "buttons", "preview", "saved", "cancelled"]


class BroadcastUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The broadcast draft or its preview is unavailable or changed")


class AudienceChanged(BroadcastUnavailable):
    pass


@dataclass(frozen=True)
class Form:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    revision: int
    phase: Phase
    audience: Audience
    body: BroadcastBody | None = field(repr=False)
    buttons: tuple[UrlButton, ...] = field(repr=False)
    selection: AudienceSelection | None = field(repr=False)
    preview_job: str | None = field(repr=False)
    expires_at: datetime
    saved_from_revision: int | None

    @property
    def result_key(self) -> str | None:
        return self.id if self.phase == "saved" else None


@dataclass(frozen=True)
class Capture:
    form: Form | None = None
    invalid: bool = False
