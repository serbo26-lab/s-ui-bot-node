"""Durable information pages carry positions and explicit configuration proposals."""

from pydantic import Field

from sui_bot.identifiers import Positive
from sui_bot.information.models import Visibility
from sui_bot.telegram.form_params import Params

PUBLIC = "information.public"
FEEDBACK = "information.feedback"
ADMIN = "admin.information"
CONFIRM = "admin.information.confirm"


class BrowseParams(Params):
    text_page: int = Field(default=0, strict=True, ge=0)
    links_page: int = Field(default=0, strict=True, ge=0, le=3)


class SettingsParams(Params):
    revision: Positive
    visibility: Visibility
