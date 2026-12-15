"""Bounded directory state stores one previous-page reference, not a cursor stack."""

from pydantic import AwareDatetime, Field

from sui_bot.identifiers import Positive
from sui_bot.telegram.form_params import Params
from sui_bot.users.directory import Mode
from sui_bot.users.models import DirectoryPosition

DIRECTORY = "admin.users"
SEARCH = "admin.users.search"
FEATURE = "admin.users.search"
PREFIX = "users"


class Cursor(Params):
    seen: AwareDatetime
    telegram_id: Positive

    def position(self) -> DirectoryPosition:
        return DirectoryPosition(self.seen, self.telegram_id)


class DirectoryParams(Params):
    mode: Mode = Mode.ACTIVE
    query: str | None = Field(default=None, min_length=1, max_length=65, repr=False)
    after: Cursor | None = None
    page: Positive = 1
    previous: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{24}$", repr=False)


class SearchParams(Params):
    input_id: str = Field(pattern=r"^[0-9a-f]{32}$", repr=False)
