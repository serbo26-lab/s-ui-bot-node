"""Link cards carry opaque references, collection revisions and original list pages."""

from pydantic import Field

from sui_bot.identifiers import Positive
from sui_bot.information.models import LinkId
from sui_bot.telegram.form_params import InputFormParams, Params

DIRECTORY = "admin.information.links"
DETAIL = "admin.information.link"
FORM = "admin.information.link.edit"


class DirectoryParams(Params):
    page: int = Field(default=0, strict=True, ge=0, le=3)


class DetailParams(Params):
    identifier: LinkId
    revision: Positive


LinkFormParams = InputFormParams
