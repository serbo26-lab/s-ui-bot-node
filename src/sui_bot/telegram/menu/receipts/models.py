"""Rendered keyboard identity ignores unrelated policy and content revisions."""

import hashlib
import json
from enum import StrEnum

from aiogram.types import ReplyKeyboardMarkup, ReplyKeyboardRemove

Keyboard = ReplyKeyboardMarkup | ReplyKeyboardRemove


class Reason(StrEnum):
    PERIODIC = "periodic"
    EVENT = "event"
    EXPLICIT = "explicit"


def fingerprint(keyboard: Keyboard) -> str:
    if not isinstance(keyboard, ReplyKeyboardMarkup | ReplyKeyboardRemove):
        raise ValueError("A menu requires a private reply keyboard")
    encoded = json.dumps(
        keyboard.model_dump(mode="json", exclude_none=True),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode()).hexdigest()
