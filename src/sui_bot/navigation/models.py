"""Versioned screen state without Telegram framework dependencies."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints

ActionName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,23}$")]


class ViewState(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    version: Literal[1] = 1
    route: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.:]{0,63}$")]
    params: dict[str, JsonValue] = Field(default_factory=dict, repr=False)
    actions: dict[ActionName, dict[str, JsonValue]] = Field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class View:
    token: str = field(repr=False)
    actor_id: int
    chat_id: int
    message_id: int | None
    state: ViewState = field(repr=False)
    parent_token: str | None = field(repr=False)
    requires_admin: bool
    created_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class ResolvedAction:
    view: View
    name: str
    params: dict[str, JsonValue] = field(repr=False)
    source_update_id: int | None = None


class NavigationUnavailable(RuntimeError):
    """Unknown, unauthorized, closed and expired references are indistinguishable."""

    def __init__(self) -> None:
        super().__init__("Navigation is unavailable")
