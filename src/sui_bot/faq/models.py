"""FAQ values are independent of Telegram handlers and framework state."""

from dataclasses import dataclass, field
from datetime import datetime

from sui_bot.content.models import RichText
from sui_bot.faq.validation import validate_title, validate_url


class FaqUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("FAQ page is unavailable")


class FaqConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("FAQ changed; refresh the preview before saving")


class FaqInvalid(ValueError):
    def __init__(self) -> None:
        super().__init__("FAQ parent, link or route would violate the tree constraints")


@dataclass(frozen=True)
class EntryDraft:
    title: str
    body: RichText = field(default_factory=lambda: RichText(""), repr=False)
    url: str | None = field(default=None, repr=False)
    enabled: bool = True

    def __post_init__(self) -> None:
        validate_title(self.title)
        if self.url is not None:
            validate_url(self.url)
        if type(self.enabled) is not bool:
            raise ValueError("FAQ visibility must be an explicit boolean")


@dataclass(frozen=True)
class Entry:
    id: int
    parent_id: int | None
    title: str
    body: RichText = field(repr=False)
    url: str | None = field(repr=False)
    enabled: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class Page:
    entry: Entry
    children: tuple[Entry, ...]
    total_children: int
    page_index: int
    revision: int


@dataclass(frozen=True)
class EntrySettings:
    entry: Entry
    revision: int
    visible: bool
    branch_size: int
    can_move_up: bool
    can_move_down: bool
