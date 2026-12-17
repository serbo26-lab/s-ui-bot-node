"""Source identifiers and assignment pages live in the opaque navigation state."""

from pydantic import Field

from sui_bot.catalog.models import CatalogKey
from sui_bot.identifiers import Positive
from sui_bot.telegram.form_params import Params

DIRECTORY = "admin.sources"
DETAIL = "admin.source"
FORM = "admin.source.edit"
PAGE_SIZE = 8


class PageParams(Params):
    page: int = Field(default=0, strict=True, ge=0, le=1_000_000)


class DetailParams(Params):
    identifier: Positive
    revision: Positive


class ChoiceParams(PageParams):
    key: CatalogKey | None = None
