"""A shared widget layout with SQL-provided copy and bounded state."""

import json
import zlib
from pathlib import Path
from typing import Any

from sui_bot.content.models import utf16_length


def widget_html() -> str:
    value = Path(__file__).with_name("card.html").read_text(encoding="utf-8")
    data = value.encode()
    if len(data) > 32768 or len(zlib.compress(data, 9)) > 4096:
        raise ValueError("Widget template exceeds Telegram's limits")
    return value


def widget_data(card: dict[str, Any]) -> str:
    value = json.dumps(card, ensure_ascii=False, separators=(",", ":"))
    if len(value.encode()) > 1024:
        raise ValueError("Widget state exceeds Telegram's limit")
    return value


def can_copy(value: str) -> bool:
    return 1 <= utf16_length(value) <= 256
