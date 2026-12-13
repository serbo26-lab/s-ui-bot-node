"""Opaque view state retains identifiers and positions, never draft text."""

from pydantic import BaseModel, ConfigDict, Field

from sui_bot.catalog.models import CatalogKey, Positive
from sui_bot.catalog.queries import CatalogPosition

SALES = "admin.sales"
DIRECTORY = "admin.catalog.directory"
OFFER = "admin.catalog.offer"
FORM = "admin.catalog.edit"


class Params(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class Cursor(Params):
    position: int = Field(strict=True, ge=0, le=9_223_372_036_854_775_807)
    key: CatalogKey

    def value(self) -> CatalogPosition:
        return CatalogPosition(self.position, self.key)


class DirectoryParams(Params):
    after: Cursor | None = None
    page: int = Field(default=1, strict=True, ge=1)


class OfferParams(Params):
    key: CatalogKey
    revision: Positive
    text_page: int = Field(default=0, strict=True, ge=0)


class FormParams(Params):
    form_id: str = Field(pattern=r"^[0-9a-f]{32}$", repr=False)
    revision: Positive
    text_page: int = Field(default=0, strict=True, ge=0)
