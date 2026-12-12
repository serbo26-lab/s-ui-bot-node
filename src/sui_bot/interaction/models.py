"""Input contexts carry opaque feature references, never message bodies."""

from dataclasses import dataclass, field
from datetime import datetime


class InputUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Input context is unavailable or the source update is stale")


@dataclass(frozen=True)
class InputContext:
    id: str = field(repr=False)
    actor_id: int
    feature: str
    reference: str = field(repr=False)
    awaiting: bool
    after_update_id: int
    created_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class Target[T]:
    """The feature creates its state inside the coordinator's transaction."""

    reference: str = field(repr=False)
    awaiting: bool
    expires_at: datetime
    value: T = field(repr=False)


@dataclass(frozen=True)
class Change[T]:
    """None finishes input; False retains a feature's non-input preview."""

    value: T = field(repr=False)
    awaiting: bool | None
