"""Shared validated references for owner-bound Telegram forms."""

from pydantic import BaseModel, ConfigDict, Field

from sui_bot.identifiers import Positive


class Params(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class InputFormParams(Params):
    form_id: str = Field(pattern=r"^[0-9a-f]{32}$", repr=False)
    revision: Positive
