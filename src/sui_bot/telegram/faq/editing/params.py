"""Only stable IDs and displayed revisions travel through navigation state."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

HOME = "admin.home"
MANAGE = "admin.faq"
DRAFT = "admin.faq.draft"
SETTINGS = "admin.faq.settings"
CONFIRM = "admin.faq.confirm"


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


class ConfirmParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    entry_id: int = Field(strict=True, ge=0)
    revision: int = Field(strict=True, ge=1)
    operation: Literal["delete", "clear"]
    return_token: str = Field(pattern=r"^[A-Za-z0-9_-]{24}$", repr=False)

    @model_validator(mode="after")
    def valid_target(self) -> ConfirmParams:
        if (self.operation == "clear") != (self.entry_id == 0):
            raise ValueError("FAQ clearing targets the root; branch deletion targets a section")
        return self
