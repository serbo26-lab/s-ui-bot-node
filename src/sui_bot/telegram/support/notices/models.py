"""Only references and bounded delivery phases belong in notification metadata."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sui_bot.navigation.models import View
from sui_bot.telegram.screens import Screen

SCOPE = "support.notice"
CLEANUP = "support.notice_cleanup"
NOTICE = "support.notice"
ADMIN_NOTICE = "admin.support.notice"
NoticePhase = Literal[
    "queued", "controls", "current", "superseded", "opened", "failed", "ambiguous", "stopped"
]


class NoticeUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Support notification is unavailable")


@dataclass(frozen=True)
class Intent:
    id: int
    ticket_id: int
    message_id: int
    owner_id: int = field(repr=False)
    sender_id: int = field(repr=False)
    audience: Literal["owner", "administrators"]
    kind: Literal["message", "auto_close"]
    created_at: datetime


@dataclass(frozen=True)
class PreparedNotice:
    view: View = field(repr=False)
    screen: Screen = field(repr=False)


@dataclass(frozen=True)
class Notice:
    id: int
    intent_id: int
    ticket_id: int
    actor_id: int = field(repr=False)
    requires_admin: bool
    token: str = field(repr=False)
    phase: NoticePhase
    send_job: str = field(repr=False)
    controls_job: str | None = field(repr=False)
    cleanup_job: str | None = field(repr=False)
    message_id: int | None
