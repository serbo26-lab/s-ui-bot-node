"""Opaque view state retains identifiers and positions, never draft text."""

from pydantic import Field

from sui_bot.catalog.models import CatalogKey, Positive
from sui_bot.catalog.publication.models import VisibilityProposal
from sui_bot.catalog.queries import CatalogPosition
from sui_bot.telegram.form_params import InputFormParams as InputFormParams
from sui_bot.telegram.form_params import Params as Params

SALES = "admin.sales"
DIRECTORY = "admin.catalog.directory"
OFFER = "admin.catalog.offer"
FORM = "admin.catalog.edit"
PERIODS = "admin.catalog.periods"
PERIOD = "admin.catalog.period"
PERIOD_FORM = "admin.catalog.period_edit"
VISIBILITY = "admin.catalog.visibility"
REMOVE = "admin.catalog.remove"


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


class VisibilityParams(Params):
    proposal: VisibilityProposal


class MoveParams(Params):
    neighbor: CatalogKey


class FormParams(InputFormParams):
    text_page: int = Field(default=0, strict=True, ge=0)


class PeriodListParams(DirectoryParams):
    key: CatalogKey


class PeriodParams(Params):
    key: CatalogKey
    period_key: CatalogKey
    revision: Positive


class NewPeriodParams(Params):
    revision: Positive
