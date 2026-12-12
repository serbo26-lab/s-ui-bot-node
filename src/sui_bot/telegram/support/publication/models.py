"""Publication state contains references, not a second copy of support history."""

from dataclasses import dataclass, field
from typing import Literal

PublicationPhase = Literal[
    "primary", "fallback", "controls", "complete", "failed", "ambiguous", "abandoned"
]


@dataclass(frozen=True)
class Publication:
    token: str = field(repr=False)
    footer_token: str = field(repr=False)
    actor_id: int = field(repr=False)
    ticket_id: int
    original_message_id: int
    requires_admin: bool
    phase: PublicationPhase
    primary_job: str | None = field(repr=False)
    fallback_job: str = field(repr=False)
    controls_job: str | None = field(repr=False)
    cleanup_job: str | None = field(repr=False)
    shown_message_id: int | None
    replaces_token: str | None = field(repr=False)
    automatic: bool
