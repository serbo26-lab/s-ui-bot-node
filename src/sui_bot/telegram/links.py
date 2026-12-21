"""Native link-copy availability uses Telegram's UTF-16 limit."""

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.identifiers import positive


def can_copy(value: str) -> bool:
    return 1 <= utf16_length(value) <= 256


def copyable_address(url: str) -> RichText:
    """Format the exact address as one inline code span, excluding surrounding labels."""
    return RichText(url, (Entity("code", 0, utf16_length(url)),))


def user_reference(user_id: int) -> RichText:
    positive(user_id)
    value = str(user_id)
    return RichText(
        value, (Entity("text_link", 0, utf16_length(value), {"url": f"tg://user?id={user_id}"}),)
    )
