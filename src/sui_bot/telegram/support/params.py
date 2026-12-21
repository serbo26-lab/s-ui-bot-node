"""Only identifiers, filters and source positions belong in callback view state."""

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from sui_bot.support.directory_models import TicketFilter, TicketPosition
from sui_bot.users.models import TelegramId

DIRECTORY = "support.directory"
HISTORY = "support.history"
ADMIN_DIRECTORY = "admin.support.directory"
ADMIN_HISTORY = "admin.support.history"


class Cursor(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    status_rank: int = Field(strict=True, ge=0, le=2)
    updated_at: AwareDatetime
    ticket_id: int = Field(strict=True, gt=0, le=9_223_372_036_854_775_807)

    def position(self) -> TicketPosition:
        return TicketPosition(self.status_rank, self.updated_at, self.ticket_id)

    @classmethod
    def from_position(cls, position: TicketPosition) -> Cursor:
        return cls(
            status_rank=position.status_rank,
            updated_at=position.updated_at,
            ticket_id=position.ticket_id,
        )


class DirectoryParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    home: bool = Field(default=False, strict=True)
    selected: TicketFilter = TicketFilter.ALL
    query: str | None = Field(default=None, repr=False, max_length=128)
    after: Cursor | None = None
    owner_id: TelegramId | None = None


class HistoryParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    ticket_id: int = Field(strict=True, gt=0, le=9_223_372_036_854_775_807)
    page: int = Field(default=1, strict=True, ge=1)
    before: int | None = Field(default=None, strict=True, gt=0, le=9_223_372_036_854_775_807)
    revision: int = Field(default=1, strict=True, gt=0)
    # Old saved navigation states can still contain a manual selection.
    presentation: Literal["native", "ordinary"] = "native"
    directory_token: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{24}$", repr=False)


def route(administrator: bool, *, history: bool = False) -> str:
    if history:
        return ADMIN_HISTORY if administrator else HISTORY
    return ADMIN_DIRECTORY if administrator else DIRECTORY
