"""The four agreed audiences share the registry and current access populations."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from sui_bot.users.access import ActiveAccessSource
from sui_bot.users.repository import TGID


class Audience(StrEnum):
    PAID = "paid_only"
    TRIAL = "trial_only"
    ACCESS = "paid_or_trial"
    KNOWN = "all_known"


@dataclass(frozen=True)
class KnownRecipient:
    telegram_id: int
    unreachable: bool = False

    def __post_init__(self) -> None:
        TGID.validate_python(self.telegram_id)
        if type(self.unreachable) is not bool:
            raise ValueError("Messaging availability must be explicit")


class KnownRecipients(Protocol):
    async def read(self) -> tuple[KnownRecipient, ...]: ...


@dataclass(frozen=True)
class AudienceSelection:
    kind: Audience
    recipients: tuple[int, ...]
    unreachable_warning: int
    excluded_unreachable: int
    excluded_administrators: int


class BroadcastAudience:
    def __init__(
        self,
        access: ActiveAccessSource,
        known: KnownRecipients,
        administrator: Callable[[int], bool],
    ) -> None:
        self.access, self.known, self.administrator = access, known, administrator

    async def observe(self, kind: Audience, *, now: datetime) -> AudienceSelection:
        if not isinstance(kind, Audience):
            raise ValueError("An agreed broadcast audience is required")
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("An audience observation needs an aware timestamp")
        members = await self.known.read()
        ids = {row.telegram_id for row in members}
        if len(ids) != len(members):
            raise ValueError("The known-user observation contains conflicting identities")
        unreachable = {row.telegram_id for row in members if row.unreachable}
        if kind == Audience.KNOWN:
            selected = ids
        else:
            access = await self.access.observe(
                now=now, paid=kind != Audience.TRIAL, trial=kind != Audience.PAID
            )
            selected = set(access.combined)
        administrators = {identifier for identifier in selected if self.administrator(identifier)}
        selected -= administrators
        unavailable = selected & unreachable
        excluded = len(unavailable) if kind == Audience.KNOWN else 0
        if kind == Audience.KNOWN:
            selected -= unavailable
        return AudienceSelection(
            kind,
            tuple(sorted(selected)),
            len(unavailable) if kind != Audience.KNOWN else 0,
            excluded,
            len(administrators),
        )
