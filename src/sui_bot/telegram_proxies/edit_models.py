"""Owner-bound commands retain the catalog revision and exact confirmation values."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from sui_bot.identifiers import Positive
from sui_bot.telegram_proxies.models import Audience, Mode, Settings, Value

Action = Literal[
    "add",
    "title",
    "url",
    "enabled",
    "mode",
    "remove",
    "up",
    "down",
    "global_enabled",
    "global_audience",
]
INPUT_ACTIONS = frozenset({"add", "title", "url"})
GLOBAL_ACTIONS = frozenset({"global_enabled", "global_audience"})


class EditUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Proxy input or confirmation is unavailable")


class Request(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    action: Action
    revision: Positive
    target: Positive | None = None
    mode: Mode | None = None
    audience: Audience | None = None

    @model_validator(mode="after")
    def applicable_fields(self) -> Request:
        needs_target = self.action not in GLOBAL_ACTIONS | {"add"}
        if needs_target != (self.target is not None):
            raise ValueError("The command target must match its action")
        if (self.action == "mode") != (self.mode is not None):
            raise ValueError("Only a visibility command accepts an entry mode")
        if (self.action == "global_audience") != (self.audience is not None):
            raise ValueError("Only an audience command accepts a default audience")
        return self


class Draft(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    title: str | None = None
    url: str | None = None
    enabled: bool = True
    mode: Mode = Mode.INHERIT
    audience: Audience = Audience.PAID

    def value(self) -> Value:
        if self.title is None or self.url is None:
            raise EditUnavailable()
        return Value(title=self.title, url=self.url, enabled=self.enabled, mode=self.mode)

    def settings(self) -> Settings:
        return Settings(enabled=self.enabled, audience=self.audience)


@dataclass(frozen=True)
class Form:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    request: Request
    revision: int
    phase: str
    draft: Draft = field(repr=False)
    expires_at: datetime
    saved_from_revision: int | None
    result_key: str | None


@dataclass(frozen=True)
class Capture:
    form: Form | None
    invalid: bool = False


def input_phase(request: Request) -> str:
    if request.action in {"add", "title"}:
        return "title"
    return "url" if request.action == "url" else "preview"
