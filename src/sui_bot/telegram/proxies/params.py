"""Page positions and revisioned entry references stay inside opaque navigation state."""

from pydantic import Field

from sui_bot.identifiers import Positive
from sui_bot.telegram.form_params import Params

PUBLIC = "proxy.catalog"
DIRECTORY = "admin.proxies"
DETAIL = "admin.proxy"
FORM = "admin.proxy.edit"
PAGE_SIZE = 8


class PageParams(Params):
    page: int = Field(default=0, strict=True, ge=0, le=1_000_000)
    text_page: int = Field(default=0, strict=True, ge=0, le=100)


class DetailParams(Params):
    identifier: Positive
    revision: Positive
