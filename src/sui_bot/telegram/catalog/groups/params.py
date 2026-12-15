"""Group navigation stores only references, revisions and opaque page positions."""

from pydantic import Field

from sui_bot.integrations.panel.native.groups import GroupName
from sui_bot.telegram.catalog.params import OfferParams, Params

GROUPS = "admin.catalog.groups"
GROUP_FORM = "admin.catalog.group_confirm"


class GroupListParams(OfferParams):
    offer_origin: str = Field(pattern=r"^[A-Za-z0-9_-]{24}$", repr=False)
    cursor: str | None = Field(default=None, min_length=1, max_length=2048, repr=False)
    page: int = Field(default=1, strict=True, ge=1)


class SelectionParams(Params):
    group_name: GroupName
