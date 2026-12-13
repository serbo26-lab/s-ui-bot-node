"""Text screens carry stable slot references, content revisions and preview positions."""

from pydantic import Field

from sui_bot.identifiers import Positive
from sui_bot.telegram.form_params import InputFormParams, Params

DIRECTORY = "admin.texts"
SLOT = "admin.texts.slot"
FORM = "admin.texts.edit"


class SlotParams(Params):
    key: str = Field(strict=True, min_length=1, max_length=128)
    revision: Positive
    text_page: int = Field(default=0, strict=True, ge=0)
    raw: bool = Field(default=False, strict=True)


class TextFormParams(InputFormParams):
    text_page: int = Field(default=0, strict=True, ge=0)
    raw: bool = Field(default=False, strict=True)
