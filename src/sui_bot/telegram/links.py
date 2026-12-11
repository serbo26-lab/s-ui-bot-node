"""Native link-copy availability uses Telegram's UTF-16 limit."""

from sui_bot.content.models import utf16_length


def can_copy(value: str) -> bool:
    return 1 <= utf16_length(value) <= 256
