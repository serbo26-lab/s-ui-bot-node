"""Frozen observations describe sent text, not an authoritative subscription ledger."""

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime

from sui_bot.reminders.models import Kind, QueueItem, Stage, Target


def item_json(item: QueueItem) -> str:
    return json.dumps(asdict(item), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def item_from(value: str) -> QueueItem:
    raw = json.loads(value)
    target = raw["target"]
    target["kind"] = Kind(target["kind"])
    return QueueItem(Target(**target), Stage(raw["stage"]), raw["informational"])


@dataclass(frozen=True)
class Generation:
    id: int
    reference: str = field(repr=False)
    generation: int
    item: QueueItem = field(repr=False)
    policy_json: str = field(repr=False)
    template_key: str
    template_revision: int
    view_token: str = field(repr=False)
    send_job: str = field(repr=False)
    controls_job: str | None = field(repr=False)
    prepared_at: datetime
    invalidated: bool


class NoticeUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The reminder decision is unavailable")
