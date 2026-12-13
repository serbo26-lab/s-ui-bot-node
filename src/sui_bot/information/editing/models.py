"""An information command preserves exact staged values and a source revision."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from sui_bot.identifiers import Positive
from sui_bot.information.models import LinkId, LinkValue

LinkAction = Literal["create", "label", "url", "visibility", "remove", "up", "down"]


class LinkEditUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Information link input or confirmation is unavailable")


class LinkRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    action: LinkAction
    revision: Positive
    target: LinkId | None = None

    @model_validator(mode="after")
    def target_presence(self) -> LinkRequest:
        if (self.action == "create") != (self.target is None):
            raise ValueError("Only link creation has no existing target")
        return self


@dataclass(frozen=True)
class LinkForm:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    request: LinkRequest
    revision: int
    phase: str
    label: str | None = field(repr=False)
    url: str | None = field(repr=False)
    enabled: bool
    expires_at: datetime
    saved_from_revision: int | None
    result_key: str | None

    @property
    def value(self) -> LinkValue:
        if self.label is None or self.url is None:
            raise LinkEditUnavailable()
        return LinkValue(label=self.label, url=self.url, enabled=self.enabled)


@dataclass(frozen=True)
class LinkCapture:
    form: LinkForm | None
    invalid: bool = False
