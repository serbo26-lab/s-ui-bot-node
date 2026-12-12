"""A private-message acknowledgement must identify the requested chat and target."""

from typing import Any

from aiogram.types import Message


def known_message(result: Any, recipient_id: int, *, expected: int | None = None) -> int | None:
    if (
        not isinstance(result, Message)
        or result.chat.id != recipient_id
        or result.message_id <= 0
        or (expected is not None and result.message_id != expected)
    ):
        return None
    return result.message_id


def require_message(result: Any, recipient_id: int, message_id: int) -> None:
    if known_message(result, recipient_id, expected=message_id) is None:
        raise ValueError("The Telegram acknowledgement does not confirm the requested message")
