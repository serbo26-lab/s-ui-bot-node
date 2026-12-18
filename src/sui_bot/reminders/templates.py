"""The eleven agreed notice slots share one variable and selection contract."""

from dataclasses import dataclass
from types import MappingProxyType

from sui_bot.reminders.models import Kind, QueueItem, Stage

VARIABLES = frozenset({"subscription_name", "tariff", "expires_at", "remaining", "bot_name"})
PREFIX = "reminders.notice."


@dataclass(frozen=True)
class NoticeTemplate:
    kind: Kind
    stage: Stage
    informational: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.kind, Kind) or not isinstance(self.stage, Stage):
            raise ValueError("An explicit reminder kind and stage are required")
        if type(self.informational) is not bool or (
            self.informational and (self.kind != Kind.TRIAL or self.stage != Stage.EXPIRED)
        ):
            raise ValueError("Only trial expiry can have the paid-access informational variant")

    @property
    def key(self) -> str:
        suffix = ".with_paid" if self.informational else ""
        return PREFIX + self.kind + "." + self.stage + suffix

    @classmethod
    def for_item(cls, item: QueueItem) -> NoticeTemplate:
        return cls(item.target.kind, item.stage, item.informational)


TEMPLATES = MappingProxyType(
    {
        selected.key: selected
        for selected in (
            *(NoticeTemplate(kind, stage) for kind in Kind for stage in Stage),
            NoticeTemplate(Kind.TRIAL, Stage.EXPIRED, True),
        )
    }
)


def notice_template(key: str) -> NoticeTemplate:
    try:
        return TEMPLATES[key]
    except KeyError:
        raise ValueError("The reminder template is not registered") from None
