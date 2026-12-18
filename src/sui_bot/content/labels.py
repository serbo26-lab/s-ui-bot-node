"""One UTF-16 and single-line contract for administrator-defined button labels."""

from sui_bot.content.models import utf16_length


def validate_button_label(value: str) -> str:
    if (
        not value.strip()
        or utf16_length(value) > 64
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ValueError("A button needs a short single-line label")
    return value
