"""Group previews store verified read facts without owning technical configuration."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

from sui_bot.integrations.panel.models import AccessProfile, Capabilities


class GroupReader(Protocol):
    async def capabilities(self) -> Capabilities: ...

    async def access_profile(self, profile_id: str) -> AccessProfile: ...


class GroupUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The group is unavailable for confirmed catalog selection")


class GroupChanged(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The panel group changed after the preview")


@dataclass(frozen=True)
class GroupBinding:
    offer_key: str
    panel_id: str
    profile_id: str
    profile_revision: int
    verified_at: datetime


@dataclass(frozen=True)
class BindingForm:
    id: str = field(repr=False)
    actor_id: int = field(repr=False)
    origin_token: str = field(repr=False)
    offer_key: str
    base_revision: int
    panel_id: str
    profile: AccessProfile
    revision: int
    phase: Literal["preview", "saved", "cancelled"]
    expires_at: datetime
    saved_from_revision: int | None

    @property
    def result_key(self) -> str | None:
        return self.offer_key if self.phase == "saved" else None
