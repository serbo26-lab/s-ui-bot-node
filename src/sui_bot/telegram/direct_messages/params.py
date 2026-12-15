"""Owner-bound form references and keyset positions contain no message text."""

from pydantic import AwareDatetime, Field

from sui_bot.identifiers import Positive
from sui_bot.telegram.form_params import InputFormParams, Params
from sui_bot.users.models import DirectoryPosition

FORM = "admin.direct_message"
PREFIX = "direct_message"


class Position(Params):
    seen: AwareDatetime
    telegram_id: Positive

    def directory(self) -> DirectoryPosition:
        return DirectoryPosition(self.seen, self.telegram_id)


class FormParams(InputFormParams):
    text_page: int = Field(default=0, strict=True, ge=0)
    after: Position | None = None
