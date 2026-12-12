"""Only stable IDs and displayed revisions travel through navigation state."""

from pydantic import BaseModel, ConfigDict, Field

HOME = "admin.home"
MANAGE = "admin.faq"
DRAFT = "admin.faq.draft"


class ManageParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    entry_id: int = Field(default=0, strict=True, ge=0)
    children_page: int = Field(default=0, strict=True, ge=0, le=1_000_000)
    revision: int = Field(default=1, strict=True, ge=1)


class DraftParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    draft_id: str = Field(pattern=r"^[0-9a-f]{32}$", repr=False)
    revision: int = Field(strict=True, ge=1)
    text_page: int = Field(default=0, strict=True, ge=0, le=1_000_000)
