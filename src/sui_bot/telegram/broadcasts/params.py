"""Callback data carries only a bound draft revision, never recipient lists or text."""

from pydantic import Field

from sui_bot.telegram.form_params import Params

FORM = "admin.broadcast.form"
PREFIX = "broadcast"


class FormParams(Params):
    form_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    revision: int = Field(strict=True, gt=0)
