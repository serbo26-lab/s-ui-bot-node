"""Bounded ticket directory values; cursors retain status and public activity."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sui_bot.identifiers import positive
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.models import Ticket


class TicketFilter(StrEnum):
    ALL = "all"
    OPEN = "open"
    ANSWERED = "answered"
    CLOSED = "closed"


@dataclass(frozen=True)
class TicketPosition:
    status_rank: int
    updated_at: datetime
    ticket_id: int

    def __post_init__(self) -> None:
        if type(self.status_rank) is not int or not 0 <= self.status_rank <= 2:
            raise ValueError("Invalid support status position")
        positive(self.ticket_id)
        to_timestamp(self.updated_at)


@dataclass(frozen=True)
class TicketSummary:
    ticket: Ticket
    current_username: str | None = field(repr=False)
    unseen_messages: int


@dataclass(frozen=True)
class TicketPage:
    tickets: tuple[TicketSummary, ...]
    next_position: TicketPosition | None
